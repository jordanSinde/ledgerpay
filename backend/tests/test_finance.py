import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier

import pytest
from django.core import mail
from django.db import (
    IntegrityError,
    close_old_connections,
    connection,
    connections,
    transaction,
)
from django.utils import timezone

from core import finance, maintenance
from core.models import (
    Account,
    AuditEvent,
    BalanceSnapshot,
    Journal,
    Operation,
    Outbox,
    Posting,
)


def post(user, kind, amount, recipient=None):
    item = finance.draft(user.wallet, kind, amount, recipient)
    return finance.confirm(item.pk, user, str(uuid.uuid4()))


def balance(user):
    return Account.objects.get(pk=user.wallet.account_id).balance


def parallel(jobs):
    barrier = Barrier(len(jobs))

    def run(fn):
        close_old_connections()
        try:
            barrier.wait(timeout=10)
            return fn()
        except finance.DomainError as exc:
            return exc.code
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=len(jobs)) as pool:
        return list(pool.map(run, jobs, timeout=25))


def test_money_postings_and_snapshots(clients):
    alice, bob = clients
    deposit = post(alice, "DEPOSIT", 125_000)
    transfer = post(alice, "TRANSFER", 25_000, bob.wallet)
    withdraw = post(bob, "WITHDRAW", 5_000)
    assert [balance(alice), balance(bob)] == [100_000, 20_000]
    assert Account.objects.get(kind="SIMULATION").balance == 120_000
    for item in (deposit, transfer, withdraw):
        lines = list(item.journal.postings.order_by("debit"))
        assert [(line.debit, line.amount) for line in lines] == [
            (False, item.amount),
            (True, item.amount),
        ]
    assert set(
        BalanceSnapshot.objects.filter(operation=transfer).values_list(
            "before", "after"
        )
    ) == {
        (125_000, 100_000),
        (0, 25_000),
    }
    assert Outbox.objects.count() == 4
    assert not maintenance.reconcile().anomalies


@pytest.mark.parametrize("value", [0, -1, 1_000_001, True, 14.0, "12"])
def test_amount_rejects_invalid_values(clients, value):
    with pytest.raises(finance.DomainError, match="amount_out_of_range"):
        finance.draft(clients[0].wallet, "DEPOSIT", value)
    assert Operation.objects.count() == 0


def test_insufficient_suspension_and_self_transfer(clients):
    alice, bob = clients
    with pytest.raises(finance.DomainError, match="recipient_unavailable"):
        finance.draft(alice.wallet, "TRANSFER", 1, alice.wallet)
    insufficient = post(alice, "WITHDRAW", 1)
    assert insufficient.status == "FAILED"
    assert insufficient.failure == "insufficient_funds"
    pending = finance.draft(alice.wallet, "TRANSFER", 1, bob.wallet)
    finance.suspend(bob.wallet.pk, alice, True, "Test")
    failed = finance.confirm(pending.pk, alice, str(uuid.uuid4()))
    assert failed.failure == "recipient_unavailable"
    assert not Journal.objects.exists()


def test_database_constraints_and_immutable_rows(clients):
    alice, _ = clients
    operation = post(alice, "DEPOSIT", 1)
    with pytest.raises(IntegrityError), transaction.atomic():
        Posting.objects.filter(journal=operation.journal).update(amount=2)
    with pytest.raises(IntegrityError), transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute(
                "DELETE FROM core_posting WHERE journal_id = %s", [operation.journal.pk]
            )
    with pytest.raises(IntegrityError), transaction.atomic():
        Account.objects.filter(pk=alice.wallet.account_id).update(balance=-1)
    with pytest.raises(IntegrityError), transaction.atomic():
        incomplete = finance.draft(alice.wallet, "DEPOSIT", 5)
        Journal.objects.create(operation=incomplete)
        Operation.objects.filter(pk=incomplete.pk).update(
            status="SUCCEEDED", completed_at=timezone.now()
        )
    assert Journal.objects.count() == 1


@pytest.mark.parametrize("stage", ["first_write", "projection"])
def test_partial_posting_rollback(clients, stage, monkeypatch):
    alice, bob = clients
    post(alice, "DEPOSIT", 30_000)
    item = finance.draft(alice.wallet, "TRANSFER", 25_000, bob.wallet)
    key = str(uuid.uuid4())

    def fail(*args, **kwargs):
        raise RuntimeError("Injected")

    with monkeypatch.context() as patch, pytest.raises(RuntimeError, match="Injected"):
        if stage == "projection":
            patch.setattr(Account, "save", fail)
        finance.confirm(
            item.pk,
            alice,
            key,
            after_first_posting=fail if stage == "first_write" else None,
        )
    item.refresh_from_db()
    assert item.status == "PENDING"
    assert balance(alice) == 30_000 and balance(bob) == 0
    assert not Journal.objects.filter(operation=item).exists()
    assert not Outbox.objects.filter(operation=item).exists()
    assert finance.confirm(item.pk, alice, key).status == "SUCCEEDED"


def test_postgresql_double_spend(clients):
    alice, bob = clients
    post(alice, "DEPOSIT", 100_000)
    drafts = [
        finance.draft(alice.wallet, "TRANSFER", 30_000, bob.wallet) for _ in range(10)
    ]
    results = parallel(
        [
            lambda item=item: finance.confirm(item.pk, alice, str(uuid.uuid4()))
            for item in drafts
        ]
    )
    assert sum(item.status == "SUCCEEDED" for item in results) == 3
    assert sum(item.failure == "insufficient_funds" for item in results) == 7
    assert [balance(alice), balance(bob)] == [10_000, 90_000]
    assert Journal.objects.count() == 4
    assert not maintenance.reconcile().anomalies


def test_opposite_transfers_and_reconcile_under_load(clients):
    alice, bob = clients
    post(alice, "DEPOSIT", 100_000)
    post(bob, "DEPOSIT", 100_000)
    jobs = []
    for index in range(8):
        sender, recipient = (alice, bob) if index % 2 else (bob, alice)
        item = finance.draft(sender.wallet, "TRANSFER", 1_000, recipient.wallet)
        jobs.append(
            lambda sender=sender, pk=item.pk: finance.confirm(
                pk, sender, str(uuid.uuid4())
            )
        )
    results = parallel([*jobs, maintenance.reconcile, maintenance.reconcile])
    assert all(item.status == "SUCCEEDED" for item in results[:-2])
    assert all(not report.anomalies for report in results[-2:])
    assert [balance(alice), balance(bob)] == [100_000, 100_000]


def test_suspension_race(clients):
    alice, bob = clients
    post(alice, "DEPOSIT", 100_000)
    item = finance.draft(alice.wallet, "TRANSFER", 30_000, bob.wallet)
    result, _ = parallel(
        [
            lambda: finance.confirm(item.pk, alice, str(uuid.uuid4())),
            lambda: finance.suspend(bob.wallet.pk, alice, True, "Test"),
        ]
    )
    assert result.status in ["SUCCEEDED", "FAILED"]
    assert balance(bob) == (30_000 if result.status == "SUCCEEDED" else 0)
    assert (
        finance.confirm(
            finance.draft(alice.wallet, "WITHDRAW", 1).pk, alice, str(uuid.uuid4())
        ).status
        == "SUCCEEDED"
    )


def test_simultaneous_replays_and_key_conflict(clients):
    alice, bob = clients
    post(alice, "DEPOSIT", 100_000)
    item = finance.draft(alice.wallet, "TRANSFER", 25_000, bob.wallet)
    key = str(uuid.uuid4())
    replies = parallel(
        [lambda: finance.confirm(item.pk, alice, key)] * 5
        + [
            lambda: finance.confirm(item.pk, alice, str(uuid.uuid4())),
        ]
    )
    assert len({reply.reference for reply in replies}) == 1
    assert balance(alice) == 75_000
    assert finance.confirm(item.pk, alice, key).reference == item.reference
    new = finance.draft(alice.wallet, "TRANSFER", 25_000, bob.wallet)
    with pytest.raises(finance.DomainError, match="key_conflict"):
        finance.confirm(new.pk, alice, key)
    assert Journal.objects.count() == 2


def test_simultaneous_compensation(clients):
    alice, bob = clients
    post(alice, "DEPOSIT", 100_000)
    item = post(alice, "TRANSFER", 25_000, bob.wallet)
    same_key = str(uuid.uuid4())
    replies = parallel(
        [
            lambda: finance.reverse(item.pk, alice, same_key, "Correction"),
            lambda: finance.reverse(item.pk, alice, same_key, "Correction"),
        ]
    )
    assert replies[0].pk == replies[1].pk
    item.refresh_from_db()
    assert item.status == "REVERSED"
    assert item.journal.postings.count() == 2
    assert Operation.objects.filter(original=item).count() == 1
    assert balance(alice) == 100_000 and balance(bob) == 0
    with pytest.raises(finance.DomainError, match="already_reversed"):
        finance.reverse(item.pk, alice, str(uuid.uuid4()), "Nouvelle correction")


def test_compensation_refusal_is_audited(clients):
    alice, bob = clients
    post(alice, "DEPOSIT", 50_000)
    item = post(alice, "TRANSFER", 50_000, bob.wallet)
    post(bob, "WITHDRAW", 30_000)
    key = str(uuid.uuid4())
    for _ in range(2):
        with pytest.raises(finance.DomainError, match="insufficient_funds"):
            finance.reverse(item.pk, alice, key, "Correction")
    assert (
        AuditEvent.objects.filter(
            action="compensation", reason="insufficient_funds"
        ).count()
        == 1
    )
    assert not Operation.objects.filter(original=item).exists()


def test_reconciliation_detects_without_repair(clients):
    alice, _ = clients
    post(alice, "DEPOSIT", 100)
    Account.objects.filter(pk=alice.wallet.account_id).update(balance=101)
    record = maintenance.reconcile()
    assert {entry["code"] for entry in record.anomalies} == {
        "projection",
        "simulation_total",
    }
    assert balance(alice) == 101


def test_outbox_retry_and_lease(clients, settings, monkeypatch):
    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
    alice, _ = clients
    operation = post(alice, "DEPOSIT", 100)
    first = maintenance.claim_notification()
    assert first.state == "sending"
    assert maintenance.claim_notification() is None
    Outbox.objects.filter(pk=first.pk).update(
        due_at=timezone.now() - timedelta(seconds=1)
    )
    with monkeypatch.context() as patch:
        patch.setattr(maintenance, "send_mail", lambda *args: 0)
        assert maintenance.process_one()
    first.refresh_from_db()
    assert first.state == "pending" and first.attempts == 2
    Outbox.objects.filter(pk=first.pk).update(
        due_at=timezone.now() - timedelta(seconds=1)
    )
    assert maintenance.process_one()
    first.refresh_from_db()
    assert first.state == "sent" and len(mail.outbox) == 1
    assert operation.journal.postings.count() == 2 and balance(alice) == 100
