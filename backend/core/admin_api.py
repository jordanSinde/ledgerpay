from django.db import transaction
from django.db.models import Count, Q, Sum
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework.decorators import api_view
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response

from . import finance, read
from .api import IDEMPOTENCY, data, key_for, paginated
from .http import error
from .maintenance import reconcile
from .models import (
    AuditEvent,
    BalanceSnapshot,
    Operation,
    Posting,
    ReconciliationRun,
    Wallet,
)
from .serializers import HistoryFilters, ReasonInput, ReverseInput


def require(request, permission):
    if not request.user.has_perm(f"core.{permission}"):
        raise PermissionDenied("Vous n’avez pas accès à cette action.")


def wallet_record(wallet):
    return {
        **read.wallet_data(wallet),
        "email": wallet.user.email,
        "name": wallet.user.get_full_name(),
    }


def line_record(line):
    return {
        "id": line.pk,
        "account": line.account_id,
        "side": "Débit" if line.debit else "Crédit",
        "amount": line.amount,
        "reference": str(line.journal.operation.reference),
        "operation_id": str(line.journal.operation_id),
    }


def audit_record(item):
    return {
        "id": item.pk,
        "actor": item.actor.email if item.actor else None,
        "action": item.action,
        "target": item.target,
        "outcome": item.outcome,
        "reason": item.reason,
        "created_at": item.created_at,
    }


def report_record(run):
    return {
        "id": run.pk,
        "started_at": run.started_at,
        "finished_at": run.finished_at,
        "accounts": run.accounts,
        "journals": run.journals,
        "anomalies": run.anomalies,
    }


@extend_schema(responses=dict)
@api_view(["GET"])
def overview(request):
    require(request, "view_financial_data")
    recent = ReconciliationRun.objects.order_by("-pk").first()
    posted = Operation.objects.filter(status__in=["SUCCEEDED", "REVERSED"])
    return Response(
        {
            "wallets": Wallet.objects.count(),
            "suspended": Wallet.objects.filter(suspended=True).count(),
            "succeeded": posted.count(),
            "failed": Operation.objects.filter(status="FAILED").count(),
            "volumes": list(
                posted.values("kind")
                .annotate(volume=Sum("amount"), count=Count("pk"))
                .order_by("kind")
            ),
            "latest_report": report_record(recent) if recent else None,
        }
    )


def wallet_query(request):
    query = Wallet.objects.select_related("user", "account").order_by("pk")
    if search := request.query_params.get("query", "").strip()[:254]:
        query = query.filter(
            Q(user__email__icontains=search)
            | Q(user__first_name__icontains=search)
            | Q(user__last_name__icontains=search)
            | Q(pk__icontains=search)
        )
    return query


@extend_schema(responses=dict)
@api_view(["GET"])
def wallets(request):
    require(request, "view_financial_data")
    return paginated(request, wallet_query(request), wallet_record)


@extend_schema(responses=dict)
@api_view(["GET"])
def wallet_detail(request, pk):
    require(request, "view_financial_data")
    wallet = get_object_or_404(Wallet.objects.select_related("user", "account"), pk=pk)
    history = read.transaction_queryset(wallet).order_by("-created_at")[:10]
    return Response(
        {
            **wallet_record(wallet),
            "transactions": [read.operation_data(item, wallet) for item in history],
        }
    )


def set_wallet_status(request, pk, state):
    require(request, "suspend_wallet")
    reason = data(ReasonInput, request)["reason"]
    get_object_or_404(Wallet, pk=pk)
    return Response(wallet_record(finance.suspend(pk, request.user, state, reason)))


@extend_schema(request=ReasonInput, responses=dict)
@api_view(["POST"])
def suspend(request, pk):
    return set_wallet_status(request, pk, True)


@extend_schema(request=ReasonInput, responses=dict)
@api_view(["POST"])
def reactivate(request, pk):
    return set_wallet_status(request, pk, False)


def operation_record(item):
    return {**read.operation_data(item, item.owner), "owner": item.owner.user.email}


@extend_schema(parameters=[HistoryFilters], responses=dict)
@api_view(["GET"])
def transactions(request):
    require(request, "view_financial_data")
    query = Operation.objects.select_related(
        "owner__user", "recipient__user", "reversal"
    )
    return paginated(
        request, read.history_filters(query, request.query_params), operation_record
    )


@extend_schema(responses=dict)
@api_view(["GET"])
def transaction_detail(request, pk):
    require(request, "view_financial_data")
    item = get_object_or_404(
        Operation.objects.select_related("owner__user", "recipient__user", "reversal"),
        pk=pk,
    )
    lines = (
        Posting.objects.filter(journal__operation=item)
        .select_related("journal__operation")
        .order_by("-debit")
    )
    snapshots = BalanceSnapshot.objects.filter(operation=item).select_related(
        "wallet__user"
    )
    return Response(
        {
            **operation_record(item),
            "postings": [line_record(line) for line in lines],
            "snapshots": [
                {
                    "wallet": snap.wallet_id,
                    "name": snap.wallet.user.get_full_name(),
                    "before": snap.before,
                    "after": snap.after,
                }
                for snap in snapshots
            ],
        }
    )


@extend_schema(request=ReverseInput, parameters=[IDEMPOTENCY], responses=dict)
@api_view(["POST"])
def reverse(request, pk):
    require(request, "reverse_transaction")
    fields = data(ReverseInput, request)
    if not request.user.check_password(fields["current_password"]):
        AuditEvent.objects.create(
            actor=request.user,
            action="compensation",
            target=str(pk),
            outcome="FAILED",
            reason="wrong_password",
        )
        return error("wrong_password", 403)
    get_object_or_404(Operation, pk=pk)
    inverse = finance.reverse(pk, request.user, key_for(request), fields["reason"])
    return Response(operation_record(inverse))


@extend_schema(responses=dict)
@api_view(["GET"])
def ledger(request):
    require(request, "view_financial_data")
    query = Posting.objects.select_related("journal__operation").order_by(
        "-journal_id", "-debit"
    )
    if account := request.query_params.get("account", ""):
        if account.isascii() and account.isdigit() and len(account) <= 18:
            query = query.filter(account_id=account)
        else:
            return error("validation", 400)
    if reference := request.query_params.get("reference", "")[:36]:
        query = query.filter(journal__operation__reference__icontains=reference)
    return paginated(request, query, line_record)


@extend_schema(responses=dict)
@api_view(["GET"])
def audit(request):
    require(request, "view_audit")
    query = AuditEvent.objects.select_related("actor").order_by("-pk")
    return paginated(request, query, audit_record)


@extend_schema(responses=dict)
@api_view(["GET"])
def reports(request):
    require(request, "view_financial_data")
    return paginated(request, ReconciliationRun.objects.order_by("-pk"), report_record)


@extend_schema(request=None, responses=dict)
@api_view(["POST"])
def run_report(request):
    require(request, "run_reconciliation")
    run = reconcile()
    with transaction.atomic():
        AuditEvent.objects.create(
            actor=request.user, action="reconciliation", target=str(run.pk)
        )
    return Response(report_record(run), status=201)
