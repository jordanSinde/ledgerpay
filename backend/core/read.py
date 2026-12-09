from collections import defaultdict
from datetime import timedelta

from django.conf import settings
from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from .finance import Kind, Status
from .models import BalanceSnapshot, Operation
from .serializers import HistoryFilters

TYPE_LABELS = {
    Kind.DEPOSIT: "Dépôt",
    Kind.TRANSFER: "Transfert",
    Kind.WITHDRAW: "Retrait",
    Kind.REVERSAL: "Compensation",
}


def display_name(user):
    return (
        f"{user.first_name} {user.last_name[:1]}.".strip()
        if user.last_name
        else user.first_name
    )


def transaction_queryset(wallet):
    return Operation.objects.filter(
        Q(owner=wallet) & ~Q(status=Status.PENDING)
        | Q(recipient=wallet, status__in=[Status.SUCCEEDED, Status.REVERSED]),
    ).select_related("owner__user", "recipient__user", "original", "reversal")


def operation_data(operation, wallet, snapshot=None):
    if snapshot is None:
        snapshot = BalanceSnapshot.objects.filter(
            operation=operation, wallet=wallet
        ).first()
    other = operation.recipient if operation.owner_id == wallet.pk else operation.owner
    reversal = getattr(operation, "reversal", None)
    data = {
        "id": operation.pk,
        "reference": operation.reference,
        "kind": operation.kind,
        "status": operation.status,
        "amount": operation.amount,
        "currency": "XAF",
        "fee": 0,
        "counterparty": display_name(other.user) if other else "Compte de simulation",
        "note": operation.note,
        "failure": operation.failure,
        "created_at": operation.created_at,
        "completed_at": operation.completed_at,
        "before": snapshot.before if snapshot else None,
        "after": snapshot.after if snapshot else None,
        "original_id": operation.original_id,
        "reversal_id": reversal.pk if reversal else None,
        "reversed_at": reversal.completed_at if reversal else None,
    }
    if operation.status == Status.PENDING:
        delta = (
            operation.amount if operation.kind == Kind.DEPOSIT else -operation.amount
        )
        data["estimate"] = wallet.account.balance + delta
    return data


def wallet_data(wallet):
    return {
        "id": wallet.pk,
        "balance": wallet.account.balance,
        "suspended": wallet.suspended,
        "currency": "XAF",
        "minimum": settings.OPERATION_MIN,
        "maximum": settings.OPERATION_MAX,
    }


def history_filters(query, params, export=False):
    form = HistoryFilters(data=params)
    form.is_valid(raise_exception=True)
    filters = form.validated_data.copy()
    if export:
        filters.setdefault("end", timezone.localdate())
        filters.setdefault("start", filters["end"] - timedelta(days=90))
        if not 0 <= (filters["end"] - filters["start"]).days <= 366:
            raise ValidationError({"end": "L’export couvre au maximum 366 jours."})
    fields = {
        "reference": "reference__icontains",
        "kind": "kind",
        "status": "status",
        "start": "created_at__date__gte",
        "end": "created_at__date__lte",
        "minimum": "amount__gte",
        "maximum": "amount__lte",
    }
    return query.filter(
        **{fields[field]: value for field, value in filters.items()}
    ).order_by("-created_at", "-pk")


def summary(wallet):
    now = timezone.localdate()
    points = defaultdict(lambda: {"incoming": 0, "outgoing": 0})
    recent = list(transaction_queryset(wallet).order_by("-created_at", "-pk")[:5])
    for line in BalanceSnapshot.objects.filter(
        wallet=wallet,
        operation__completed_at__date__year=now.year,
        operation__completed_at__date__month=now.month,
    ).select_related("operation"):
        day = timezone.localtime(line.operation.completed_at).date().isoformat()
        delta = line.after - line.before
        points[day]["incoming"] += max(0, delta)
        points[day]["outgoing"] += max(0, -delta)
    return {
        "wallet": wallet_data(wallet),
        "incoming": sum(point["incoming"] for point in points.values()),
        "outgoing": sum(point["outgoing"] for point in points.values()),
        "series": [{"date": day, **points[day]} for day in sorted(points)],
        "recent": [operation_data(operation, wallet) for operation in recent],
    }
