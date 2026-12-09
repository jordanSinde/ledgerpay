import hashlib
import json
import uuid
from dataclasses import dataclass

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from .models import (
    SAFE_AMOUNT,
    Account,
    AuditEvent,
    BalanceSnapshot,
    Idempotency,
    Journal,
    Operation,
    Outbox,
    Posting,
    User,
    Wallet,
)

Kind, Status = Operation.Kind, Operation.Status
MESSAGES = {
    "insufficient_funds": "Le solde disponible est insuffisant.",
    "wallet_unavailable": "Ce portefeuille est indisponible.",
    "recipient_unavailable": "Ce bénéficiaire est indisponible.",
    "balance_limit": "Cette opération dépasserait la limite de solde.",
    "amount_out_of_range": "Le montant dépasse les limites autorisées.",
    "key_conflict": "Cette clé correspond déjà à une autre opération.",
    "already_reversed": "Cette opération a déjà été compensée.",
    "not_reversible": "Cette opération ne peut pas être compensée.",
}


@dataclass
class DomainError(Exception):
    code: str
    status: int = 409


@transaction.atomic
def register(**fields):
    user = User.objects.create_user(**fields)
    Wallet.objects.create(
        user=user, account=Account.objects.create(kind=Account.Kind.WALLET)
    )
    return user


def draft(owner, kind, amount, recipient=None, note=""):
    if (
        type(amount) is not int
        or not settings.OPERATION_MIN <= amount <= settings.OPERATION_MAX
    ):
        raise DomainError("amount_out_of_range", 400)
    if owner.suspended:
        raise DomainError("wallet_unavailable")
    if kind == Kind.TRANSFER and (
        not recipient or recipient == owner or recipient.suspended
    ):
        raise DomainError("recipient_unavailable", 400)
    return Operation.objects.create(
        owner=owner, kind=kind, amount=amount, recipient=recipient, note=note
    )


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def bind_key(actor, key, operation, *content):
    fingerprint = digest(
        json.dumps(
            [
                str(operation.pk),
                operation.kind,
                operation.amount,
                str(operation.owner_id),
                str(operation.recipient_id),
                operation.note,
                *content,
            ]
        )
    )
    _, created = Idempotency.objects.get_or_create(
        actor=actor,
        key=digest(key),
        defaults={"operation": operation, "fingerprint": fingerprint},
    )
    if (
        not created
        and not Idempotency.objects.filter(
            actor=actor,
            key=digest(key),
            fingerprint=fingerprint,
        ).exists()
    ):
        raise DomainError("key_conflict")
    return created


def lock_participants(operation):
    ids = [operation.owner_id, operation.recipient_id]
    wallets = list(Wallet.objects.select_for_update().filter(pk__in=ids).order_by("pk"))
    simulation = Account.objects.get(kind=Account.Kind.SIMULATION)
    accounts = (
        Account.objects.select_for_update()
        .filter(
            pk__in=[wallet.account_id for wallet in wallets]
            + ([simulation.pk] if len(wallets) == 1 else []),
        )
        .order_by("pk")
    )
    return (
        {wallet.pk: wallet for wallet in wallets},
        {account.pk: account for account in accounts},
        simulation.pk,
    )


def post(operation, wallets, accounts, sides, actor, after_first_posting=None):
    deltas = {}
    for account_id, debit in sides:
        account = accounts[account_id]
        increases = debit == (account.kind == Account.Kind.SIMULATION)
        delta = operation.amount if increases else -operation.amount
        if account.balance + delta < 0:
            return "insufficient_funds"
        if account.balance + delta > SAFE_AMOUNT:
            return "balance_limit"
        deltas[account_id] = delta

    journal = Journal.objects.create(operation=operation)
    for index, (account_id, debit) in enumerate(sides):
        Posting.objects.create(
            journal=journal, account_id=account_id, debit=debit, amount=operation.amount
        )
        if index == 0 and after_first_posting is not None:
            after_first_posting()
    now = timezone.now()
    for wallet in wallets.values():
        before = accounts[wallet.account_id].balance
        BalanceSnapshot.objects.create(
            operation=operation,
            wallet=wallet,
            before=before,
            after=before + deltas[wallet.account_id],
        )
        Outbox.objects.create(
            event_key=f"{operation.pk}:{wallet.user_id}",
            operation=operation,
            user_id=wallet.user_id,
            due_at=now,
        )
    for account in accounts.values():
        account.balance += deltas[account.pk]
        account.save(update_fields=["balance"])
    operation.status = Status.SUCCEEDED
    operation.completed_at = now
    operation.save(update_fields=["status", "completed_at"])
    AuditEvent.objects.create(
        actor=actor, action="post_operation", target=str(operation.pk)
    )
    return ""


def confirmation_result(operation, actor, after_first_posting):
    wallets, accounts, simulation = lock_participants(operation)
    owner = wallets[operation.owner_id]
    recipient = wallets.get(operation.recipient_id)
    if owner.suspended:
        return "wallet_unavailable"
    if recipient and recipient.suspended:
        return "recipient_unavailable"
    if not settings.OPERATION_MIN <= operation.amount <= settings.OPERATION_MAX:
        return "amount_out_of_range"
    if operation.kind == Kind.DEPOSIT:
        debit, credit = simulation, owner.account_id
    else:
        debit, credit = (
            owner.account_id,
            recipient.account_id if recipient else simulation,
        )
    return post(
        operation,
        wallets,
        accounts,
        [(debit, True), (credit, False)],
        actor,
        after_first_posting,
    )


@transaction.atomic
def confirm(operation_id, actor, key, *, after_first_posting=None):
    operation = Operation.objects.select_for_update(of=("self",)).get(
        pk=operation_id, owner__user=actor
    )
    bind_key(actor, key, operation)
    if operation.status != Status.PENDING:
        return operation
    failure = confirmation_result(operation, actor, after_first_posting)
    if failure:
        operation.status = Status.FAILED
        operation.failure = failure
        operation.completed_at = timezone.now()
        operation.save(update_fields=["status", "failure", "completed_at"])
        AuditEvent.objects.create(
            actor=actor,
            action="post_operation",
            target=str(operation.pk),
            outcome="FAILED",
            reason=failure,
        )
    return operation


def reverse(operation_id, actor, key, reason):
    failure = ""
    with transaction.atomic():
        original = Operation.objects.select_for_update().get(pk=operation_id)
        created = bind_key(actor, key, original, "reverse", reason)
        previous = AuditEvent.objects.filter(
            actor=actor, action="reverse_transaction", target=digest(key)[:40]
        ).first()
        if not created and previous:
            failure = previous.reason if previous.outcome == "FAILED" else ""
        elif original.status == Status.REVERSED:
            failure = "already_reversed"
        elif original.status != Status.SUCCEEDED or original.kind == Kind.REVERSAL:
            failure = "not_reversible"
        else:
            wallets, accounts, _ = lock_participants(original)
            sides = [
                (line.account_id, not line.debit)
                for line in original.journal.postings.all()
            ]
            attempt = transaction.savepoint()
            inverse = Operation.objects.create(
                owner_id=original.owner_id,
                recipient_id=original.recipient_id,
                original=original,
                kind=Kind.REVERSAL,
                amount=original.amount,
                note=reason,
            )
            failure = post(inverse, wallets, accounts, sides, actor)
            if failure:
                transaction.savepoint_rollback(attempt)
            else:
                transaction.savepoint_commit(attempt)
                original.status = Status.REVERSED
                original.save(update_fields=["status"])
        if created:
            AuditEvent.objects.create(
                actor=actor,
                action="reverse_transaction",
                target=digest(key)[:40],
                reason=failure or reason,
                outcome="FAILED" if failure else "SUCCEEDED",
            )
            AuditEvent.objects.create(
                actor=actor,
                action="compensation",
                target=str(original.pk),
                reason=failure or reason,
                outcome="FAILED" if failure else "SUCCEEDED",
            )
        result = None if failure else original.reversal
    if failure:
        raise DomainError(failure)
    return result


@transaction.atomic
def suspend(wallet_id, actor, suspended, reason):
    wallet = Wallet.objects.select_for_update().get(pk=wallet_id)
    wallet.suspended = suspended
    wallet.save(update_fields=["suspended"])
    AuditEvent.objects.create(
        actor=actor,
        action="suspend_wallet" if suspended else "reactivate_wallet",
        target=str(wallet.pk),
        reason=reason,
    )
    return wallet


def demo_key(label):
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"ledgerpay.local/{label}"))
