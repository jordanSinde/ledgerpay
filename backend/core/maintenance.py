import uuid
from datetime import timedelta

from django.conf import settings
from django.core.mail import send_mail
from django.db import connection, transaction
from django.db.models import Count, F, Q, Sum
from django.utils import timezone

from .models import Account, Journal, Operation, Outbox, Posting, ReconciliationRun

MAX_ATTEMPTS = 5


def reconcile():
    start = timezone.now()
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            cursor.execute("SELECT set_config('statement_timeout', '15000', true)")
        accounts = list(Account.objects.order_by("pk"))
        movements = {
            line["account_id"]: line
            for line in Posting.objects.values("account_id").annotate(
                debits=Sum("amount", filter=Q(debit=True), default=0),
                credits=Sum("amount", filter=Q(debit=False), default=0),
            )
        }
        anomalies = []
        asset, liabilities = 0, 0
        for account in accounts:
            movement = movements.get(account.pk, {"debits": 0, "credits": 0})
            expected = movement["debits"] - movement["credits"]
            if account.kind == Account.Kind.WALLET:
                expected = -expected
                liabilities += account.balance
            else:
                asset += account.balance
            if expected != account.balance:
                anomalies.append(
                    {
                        "code": "projection",
                        "account": account.pk,
                        "expected": expected,
                        "actual": account.balance,
                    }
                )
        broken = Journal.objects.annotate(
            lines=Count("postings"),
            debits=Sum("postings__amount", filter=Q(postings__debit=True)),
            credits=Sum("postings__amount", filter=Q(postings__debit=False)),
        ).exclude(
            lines=2,
            debits=F("credits"),
            debits__gt=0,
            operation__status__in=["SUCCEEDED", "REVERSED"],
        )
        anomalies.extend(
            {"code": "journal", "journal": pk}
            for pk in broken.values_list("pk", flat=True)
        )
        missing = Operation.objects.filter(
            status__in=["SUCCEEDED", "REVERSED"], journal__isnull=True
        )
        anomalies.extend(
            {"code": "missing_journal", "operation": str(pk)}
            for pk in missing.values_list("pk", flat=True)
        )
        if not any(account.kind == Account.Kind.SIMULATION for account in accounts):
            anomalies.append({"code": "missing_simulation_account"})
        if asset != liabilities:
            anomalies.append(
                {"code": "simulation_total", "asset": asset, "liabilities": liabilities}
            )
        count = Journal.objects.count()
    return ReconciliationRun.objects.create(
        started_at=start, accounts=len(accounts), journals=count, anomalies=anomalies
    )


@transaction.atomic
def claim_notification():
    candidate = (
        Outbox.objects.select_for_update(skip_locked=True)
        .filter(
            state__in=["pending", "sending"],
            due_at__lte=timezone.now(),
        )
        .order_by("due_at", "pk")
        .first()
    )
    if not candidate:
        return None
    if candidate.attempts >= MAX_ATTEMPTS:
        candidate.state = "failed"
        candidate.save(update_fields=["state"])
        return candidate
    candidate.lease = uuid.uuid4()
    candidate.state = "sending"
    candidate.attempts += 1
    candidate.due_at = timezone.now() + timedelta(minutes=2)
    candidate.save(update_fields=["lease", "attempts", "state", "due_at"])
    return candidate


def process_one():
    candidate = claim_notification()
    if candidate is None:
        return False
    if candidate.state == "failed":
        return True
    state = "sent"
    try:
        delivered = send_mail(
            "LedgerPay · Opération enregistrée",
            f"Votre opération simulée {candidate.operation.reference} a été enregistrée.",
            settings.DEFAULT_FROM_EMAIL,
            [candidate.user.email],
        )
        if delivered != 1:
            raise RuntimeError("Unexpected delivery count")
    except Exception:
        state = "failed" if candidate.attempts >= MAX_ATTEMPTS else "pending"
    Outbox.objects.filter(
        pk=candidate.pk, lease=candidate.lease, state="sending"
    ).update(
        state=state,
        lease=None,
        due_at=timezone.now() + timedelta(seconds=5 * 2**candidate.attempts),
    )
    return True
