import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from time import perf_counter

import dj_database_url
from django.conf import settings
from django.db import close_old_connections, connection, connections, transaction
from django.utils import timezone

from . import finance
from .maintenance import reconcile
from .models import Account, Journal, LabRun, Operation, Posting
from .security import rate_limit

WORKER_LOCK = 872601204
QUEUE_LOCK = 872601205
MAX_QUEUED = 16

SCENARIOS = ["double_spend", "idempotency", "rollback", "reversal", "reconciliation"]


def sandbox_configured():
    if not settings.ENABLE_LAB or not settings.LAB_DATABASE_URL:
        return False
    try:
        sandbox = dj_database_url.parse(settings.LAB_DATABASE_URL)
    except ValueError:
        return False
    return (
        sandbox["ENGINE"] == "django.db.backends.postgresql"
        and bool(sandbox["NAME"])
        and sandbox["NAME"] != connection.settings_dict["NAME"]
    )


def queue_run(user, scenario, parameters):
    rate_limit("lab", user.pk, 8, 60)
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(%s)", [QUEUE_LOCK])
        active = LabRun.objects.filter(status__in=["queued", "running"])
        if active.filter(actor=user).exists() or active.count() >= MAX_QUEUED:
            raise finance.DomainError("lab_busy")
        return LabRun.objects.create(
            actor=user, scenario=scenario, parameters=parameters
        )


def run_next():
    if not sandbox_configured():
        raise finance.DomainError("lab_disabled", 503)
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_try_advisory_lock(%s)", [WORKER_LOCK])
        if not cursor.fetchone()[0]:
            return False
    try:
        return run_claimed()
    finally:
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_unlock(%s)", [WORKER_LOCK])


def run_claimed():
    now = timezone.now()
    with transaction.atomic():
        LabRun.objects.filter(
            status="running", started_at__lt=now - timedelta(seconds=100)
        ).update(
            status="failed",
            finished_at=now,
            result={"message": "Le processus précédent s’est arrêté."},
        )
        item = (
            LabRun.objects.select_for_update(skip_locked=True)
            .filter(status="queued")
            .order_by("created_at")
            .first()
        )
        if not item:
            return False
        item.status, item.started_at = "running", now
        item.save(update_fields=["status", "started_at"])
    env = {
        **os.environ,
        "DATABASE_URL": settings.LAB_DATABASE_URL,
        "LEDGERPAY_SANDBOX_TOKEN": str(item.pk),
        "LEDGERPAY_MAIN_DATABASE": connection.settings_dict["NAME"],
        "ENABLE_LAB": "false",
        "ENABLE_DEMO_SEED": "false",
        "OPERATION_MIN": "1",
        "OPERATION_MAX": "1000000",
    }
    import json

    try:
        completed = subprocess.run(
            [
                sys.executable,
                str(settings.BASE_DIR / "manage.py"),
                "lab_scenario",
                str(item.pk),
                item.scenario,
                json.dumps(item.parameters),
            ],
            env=env,
            check=True,
            capture_output=True,
            timeout=80,
            text=True,
        )
        item.result = json.loads(completed.stdout)
        item.status = "completed"
    except (subprocess.SubprocessError, ValueError, OSError):
        item.result = {
            "message": "Exécution interrompue. Vérifiez les migrations et la connexion de la base sandbox."
        }
        item.status = "failed"
    item.finished_at = timezone.now()
    item.save(update_fields=["status", "result", "finished_at"])
    return True


class InjectedRollback(Exception):
    pass


def scenario_result(run_id, scenario, parameters):
    start = perf_counter()
    alice = finance.register(email=f"{run_id}-a@example.test", first_name="Alice")
    bob = finance.register(email=f"{run_id}-b@example.test", first_name="Bob")
    initial = parameters.get("balance", 100_000)
    topup = finance.draft(alice.wallet, "DEPOSIT", initial)
    finance.confirm(topup.pk, alice, finance.demo_key(f"{run_id}-fund"))
    scope = Operation.objects.filter(owner=alice.wallet).exclude(pk=topup.pk)
    account = alice.wallet.account
    results = []
    checks = {}
    if scenario in ("double_spend", "idempotency"):
        same = scenario == "idempotency"
        count = 5 if same else parameters.get("requests", 10)
        amount = 25_000 if same else parameters.get("amount", 30_000)
        drafts = [
            finance.draft(alice.wallet, "TRANSFER", amount, bob.wallet)
            for _ in range(1 if same else count)
        ]
        jobs = [
            (
                drafts[0 if same else index].pk,
                finance.demo_key(f"{run_id}-{0 if same else index}"),
            )
            for index in range(count)
        ]
        workers = min(count, 10)
        barrier = Barrier(workers)

        def apply(job):
            index, (operation, key) = job
            close_old_connections()
            try:
                if index < workers:
                    barrier.wait(timeout=10)
                begin = perf_counter()
                result = finance.confirm(operation, alice, key)
                return {
                    "status": result.status,
                    "reference": str(result.reference),
                    "code": result.failure,
                    "duration_ms": round((perf_counter() - begin) * 1000),
                }
            except Exception as exc:
                return {"status": "ERROR", "code": type(exc).__name__}
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=workers) as pool:
            results = list(pool.map(apply, enumerate(jobs)))
        succeeded = [result for result in results if result["status"] == "SUCCEEDED"]
        account.refresh_from_db()
        expected = min(count, initial // amount)
        if same:
            checks["same_reference"] = (
                len(succeeded) == count
                and len({r["reference"] for r in succeeded}) == 1
            )
            checks["single_debit"] = account.balance == initial - amount
        else:
            checks["expected_successes"] = len(succeeded) == expected
            checks["nonnegative_balance"] = (
                account.balance == initial - expected * amount
            )
        checks["journal_count"] = Journal.objects.filter(
            operation__in=scope
        ).count() == (1 if same else expected)
    elif scenario == "rollback":
        operation = finance.draft(alice.wallet, "TRANSFER", 25_000, bob.wallet)

        def fail():
            raise InjectedRollback

        try:
            finance.confirm(
                operation.pk,
                alice,
                finance.demo_key(str(run_id)),
                after_first_posting=fail,
            )
        except InjectedRollback:
            results.append({"status": "ROLLED_BACK"})
        operation.refresh_from_db()
        account.refresh_from_db()
        checks["rollback"] = (
            operation.status == "PENDING"
            and account.balance == initial
            and not Journal.objects.filter(
                operation=operation,
            ).exists()
            and not operation.outbox_set.exists()
        )
    elif scenario == "reversal":
        operation = finance.draft(alice.wallet, "TRANSFER", 25_000, bob.wallet)
        finance.confirm(operation.pk, alice, finance.demo_key(f"{run_id}-transfer"))
        inverse = finance.reverse(
            operation.pk, alice, finance.demo_key(f"{run_id}-reverse"), "Test sandbox"
        )
        results.append({"status": inverse.status, "reference": str(inverse.reference)})
        try:
            finance.reverse(
                operation.pk,
                alice,
                finance.demo_key(f"{run_id}-reverse-again"),
                "Test sandbox",
            )
        except finance.DomainError as exc:
            results.append({"status": "FAILED", "code": exc.code})
        account.refresh_from_db()
        operation.refresh_from_db()
        checks["single_reversal"] = (
            len(results) == 2 and results[1]["code"] == "already_reversed"
        )
        checks["restored_balance"] = (
            account.balance == initial and operation.status == "REVERSED"
        )
    elif scenario == "reconciliation":
        clean = reconcile()
        try:
            Account.objects.filter(pk=account.pk).update(balance=initial + 1)
            bad = reconcile()
            account.refresh_from_db()
            checks["projection_detected"] = any(
                anomaly["code"] == "projection" and anomaly["account"] == account.pk
                for anomaly in bad.anomalies
            )
            checks["no_repair"] = account.balance == initial + 1
            checks["baseline"] = not clean.anomalies
            results = [
                {"status": "CHECKED", "anomalies": len(clean.anomalies)},
                {"status": "CHECKED", "anomalies": len(bad.anomalies)},
            ]
        finally:
            Account.objects.filter(pk=account.pk).update(balance=initial)
    account.refresh_from_db()
    journals = Journal.objects.filter(operation__in=scope)
    postings = Posting.objects.filter(journal__in=journals)
    debit = sum(postings.filter(debit=True).values_list("amount", flat=True))
    credit = sum(postings.filter(debit=False).values_list("amount", flat=True))
    checks["balanced"] = debit == credit and postings.count() == 2 * journals.count()
    checks["no_technical_errors"] = all(
        result["status"] != "ERROR" for result in results
    )
    return {
        "duration_ms": round((perf_counter() - start) * 1000),
        "requests": len(results),
        "succeeded": sum(result["status"] == "SUCCEEDED" for result in results),
        "refused": sum(result["status"] == "FAILED" for result in results),
        "errors": sum(result["status"] == "ERROR" for result in results),
        "initial_balance": initial,
        "final_balance": account.balance,
        "journals": journals.count(),
        "debit": debit,
        "credit": credit,
        "passed": all(checks.values()),
        "checks": checks,
        "results": results,
    }
