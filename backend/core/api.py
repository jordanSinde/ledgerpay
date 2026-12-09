import csv
import uuid
from io import BytesIO

from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.contrib.sessions.models import Session
from django.core import signing
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.http import FileResponse, HttpResponse
from django.middleware.csrf import get_token
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import ValidationError
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from . import finance, read, security, serializers as forms
from .http import error
from .models import AuditEvent, Favorite, LoginSession, Operation, Pin, User, Wallet


def data(form, request):
    parsed = form(data=request.data)
    parsed.is_valid(raise_exception=True)
    return parsed.validated_data


def wallet_for(request):
    return get_object_or_404(
        Wallet.objects.select_related("user", "account"), user=request.user
    )


def public(methods):
    def decorate(view):
        endpoint = api_view(methods)(permission_classes([AllowAny])(view))
        endpoint.csrf_exempt = False
        return endpoint

    return decorate


def key_for(request):
    try:
        return str(uuid.UUID(request.headers.get("Idempotency-Key", "")))
    except ValueError:
        raise ValidationError(
            {"idempotency_key": "Une clé UUID est obligatoire."}
        ) from None


class Page(PageNumberPagination):
    page_size = 20
    page_size_query_param = "page_size"
    max_page_size = 100


def paginated(request, query, transform):
    page = Page()
    return page.get_paginated_response(
        [transform(obj) for obj in page.paginate_queryset(query, request)]
    )


def open_session(request, user):
    login(request, user)
    request.session.save()
    LoginSession.objects.get_or_create(
        user=user, session_id=request.session.session_key
    )


def person(user):
    return {
        "id": user.pk,
        "first_name": user.first_name,
        "last_name": user.last_name,
        "email": user.email,
        "phone": user.phone,
        "pin_set": Pin.objects.filter(user=user).exists(),
        "permissions": sorted(user.get_all_permissions()),
    }


@extend_schema(responses=dict)
@public(["GET"])
def csrf(request):
    get_token(request)
    return Response({"ready": True})


@extend_schema(request=forms.RegisterInput, responses=dict)
@public(["POST"])
def register(request):
    security.rate_limit("register", request.META.get("REMOTE_ADDR", ""), 12, 300)
    fields = data(forms.RegisterInput, request)
    try:
        user = finance.register(**fields)
    except IntegrityError:
        return error(
            "account_unavailable",
            409,
            {"email": ["Les coordonnées ne sont pas disponibles."]},
        )
    open_session(request, user)
    return Response(person(user), status=201)


@extend_schema(request=forms.LoginInput, responses=dict)
@public(["POST"])
def sign_in(request):
    args = data(forms.LoginInput, request)
    email = args["email"].lower()
    security.rate_limit("login_ip", request.META.get("REMOTE_ADDR", ""), 30, 300)
    security.rate_limit("login_email", email, 10, 300)
    user = authenticate(request, email=email, password=args["password"])
    if user is None:
        return error("credentials", 401)
    open_session(request, user)
    return Response(person(user))


@extend_schema(request=None, responses={204: None})
@api_view(["POST"])
def sign_out(request):
    logout(request)
    return Response(status=204)


@extend_schema(methods=["PATCH"], request=forms.ProfileInput, responses=dict)
@extend_schema(methods=["GET"], responses=dict)
@api_view(["GET", "PATCH"])
def me(request):
    user = request.user
    if request.method == "PATCH":
        fields = data(forms.ProfileInput, request)
        if not user.check_password(fields.pop("current_password")):
            return error("wrong_password", 403)
        try:
            with transaction.atomic():
                User.objects.filter(pk=user.pk).update(**fields)
                AuditEvent.objects.create(
                    actor=user, action="profile_update", target=str(user.pk)
                )
        except IntegrityError:
            return error(
                "account_unavailable",
                409,
                {"email": ["Les coordonnées ne sont pas disponibles."]},
            )
        user.refresh_from_db()
    return Response(person(user))


@extend_schema(request=forms.ChangePassword, responses={204: None})
@api_view(["POST"])
def password(request):
    fields = data(forms.ChangePassword, request)
    with transaction.atomic():
        user = User.objects.select_for_update().get(pk=request.user.pk)
        if not user.check_password(fields["current_password"]):
            return error("wrong_password", 403)
        forms.strong_password(fields["password"], user)
        user.set_password(fields["password"])
        user.save(update_fields=["password"])
        current = request.session.session_key
        session_keys = (
            LoginSession.objects.filter(user=user)
            .exclude(session_id=current)
            .values("session_id")
        )
        Session.objects.filter(pk__in=session_keys).delete()
        update_session_auth_hash(request, user)
        request.session.save()
        LoginSession.objects.get_or_create(
            user=user, session_id=request.session.session_key
        )
        AuditEvent.objects.create(
            actor=user, action="password_update", target=str(user.pk)
        )
    return Response(status=204)


@extend_schema(request=forms.SetPin, responses={204: None})
@api_view(["POST"])
def pin(request):
    fields = data(forms.SetPin, request)
    with transaction.atomic():
        security.configure_pin(request.user, fields["pin"], fields["current_password"])
        AuditEvent.objects.create(
            actor=request.user, action="pin_update", target=str(request.user.pk)
        )
    return Response(status=204)


@extend_schema(responses=dict)
@api_view(["GET"])
def sessions(request):
    query = LoginSession.objects.filter(
        user=request.user, session__expire_date__gt=timezone.now()
    )
    return Response(
        [
            {
                "id": item.pk,
                "created_at": item.created_at,
                "current": item.session_id == request.session.session_key,
            }
            for item in query.order_by("-created_at")[:100]
        ]
    )


@extend_schema(responses={204: None})
@api_view(["DELETE"])
def session_delete(request, pk):
    with transaction.atomic():
        record = get_object_or_404(
            LoginSession.objects.filter(user=request.user), pk=pk
        )
        if record.session_id == request.session.session_key:
            return error("current_session", 400)
        record.session.delete()
        AuditEvent.objects.create(
            actor=request.user, action="session_revoke", target=str(pk)
        )
    return Response(status=204)


@extend_schema(responses=dict)
@api_view(["GET"])
def wallet(request):
    return Response(read.wallet_data(wallet_for(request)))


@extend_schema(responses=dict)
@api_view(["GET"])
def summary(request):
    return Response(read.summary(wallet_for(request)))


def selection(user, wallet):
    return signing.dumps(
        {"user": user.pk, "wallet": str(wallet.pk)}, salt="beneficiary"
    )


def beneficiary_data(user, wallet):
    return {
        "id": wallet.pk,
        "name": read.display_name(wallet.user),
        "masked_id": f"•••• {str(wallet.pk)[-6:]}",
        "selection": selection(user, wallet),
    }


@extend_schema(
    parameters=[OpenApiParameter("query", str, required=True)], responses=dict
)
@api_view(["GET"])
def lookup(request):
    security.rate_limit("lookup", request.user.pk, 20, 60)
    value = request.query_params.get("query", "").strip()
    if not value or len(value) > 254:
        return error("not_found", 404)
    query = Q(user__email=value.lower())
    try:
        query |= Q(pk=uuid.UUID(value))
    except ValueError:
        try:
            query |= Q(user__phone=security.normalize_phone(value))
        except ValueError:
            pass
    target = (
        Wallet.objects.select_related("user")
        .filter(query, suspended=False)
        .exclude(user=request.user)
        .first()
    )
    if target is None:
        return error("not_found", 404)
    record = beneficiary_data(request.user, target)
    record.pop("id")
    return Response(record)


@extend_schema(responses=dict)
@api_view(["GET"])
def beneficiaries(request):
    owner = wallet_for(request)
    completed = (
        Operation.objects.filter(kind="TRANSFER", status__in=["SUCCEEDED", "REVERSED"])
        .filter(
            Q(owner=owner) | Q(recipient=owner),
        )
        .order_by("-completed_at")
        .values_list("owner_id", "recipient_id")[:100]
    )
    recent_ids = list(dict.fromkeys(b if a == owner.pk else a for a, b in completed))[
        :10
    ]
    favorites = (
        Wallet.objects.filter(favorite__user=request.user, suspended=False)
        .select_related("user")
        .order_by(
            "-favorite__created_at",
        )[:100]
    )
    indexed = (
        Wallet.objects.filter(pk__in=recent_ids, suspended=False)
        .select_related("user")
        .in_bulk()
    )
    return Response(
        {
            "favorites": [beneficiary_data(request.user, item) for item in favorites],
            "recent": [
                beneficiary_data(request.user, indexed[pk])
                for pk in recent_ids
                if pk in indexed
            ],
        }
    )


@extend_schema(request=None, responses={204: None})
@api_view(["POST", "DELETE"])
def favorite(request, pk):
    if request.method == "DELETE":
        Favorite.objects.filter(user=request.user, wallet_id=pk).delete()
    else:
        target = get_object_or_404(
            Wallet.objects.filter(suspended=False).exclude(user=request.user), pk=pk
        )
        Favorite.objects.get_or_create(user=request.user, wallet=target)
    return Response(status=204)


@extend_schema(request=forms.DraftInput, responses={201: dict})
@api_view(["POST"])
def operations(request):
    fields = data(forms.DraftInput, request)
    if not Pin.objects.filter(user=request.user).exists():
        return error("pin_required", 403)
    owner = wallet_for(request)
    recipient = None
    if token := fields.pop("destination", None):
        try:
            selected = signing.loads(token, salt="beneficiary", max_age=900)
            if selected["user"] != request.user.pk:
                raise signing.BadSignature
            recipient = Wallet.objects.select_related("user").get(
                pk=selected["wallet"], suspended=False
            )
        except (signing.BadSignature, Wallet.DoesNotExist):
            return error("recipient_unavailable", 400)
    operation = finance.draft(owner, recipient=recipient, **fields)
    return Response(read.operation_data(operation, owner), status=201)


@extend_schema(responses=dict)
@api_view(["GET"])
def operation_status(request, pk):
    owner = wallet_for(request)
    item = get_object_or_404(
        Operation.objects.select_related("recipient__user"), owner=owner, pk=pk
    )
    return Response(read.operation_data(item, owner))


IDEMPOTENCY = OpenApiParameter(
    "Idempotency-Key", uuid.UUID, OpenApiParameter.HEADER, required=True
)


@extend_schema(request=forms.PinInput, parameters=[IDEMPOTENCY], responses=dict)
@api_view(["POST"])
def confirm(request, pk):
    owner = wallet_for(request)
    get_object_or_404(
        Operation.objects.filter(owner=owner).exclude(kind=Operation.Kind.REVERSAL),
        pk=pk,
    )
    fields = data(forms.PinInput, request)
    key = key_for(request)
    code, status, retry = security.verify_pin(request.user, fields["pin"])
    if code:
        response = error(code, status)
        if retry:
            response["Retry-After"] = retry
            response.data["retry_after"] = retry
        return response
    item = finance.confirm(pk, request.user, key)
    details = read.operation_data(item, owner)
    if item.failure:
        response = error(item.failure, 409)
        response.data["operation"] = details
        return response
    return Response(details)


@extend_schema(parameters=[forms.HistoryFilters], responses=dict)
@api_view(["GET"])
def history(request):
    owner = wallet_for(request)
    query = read.history_filters(read.transaction_queryset(owner), request.query_params)
    return paginated(request, query, lambda entry: read.operation_data(entry, owner))


@extend_schema(responses=dict)
@api_view(["GET"])
def detail(request, pk):
    owner = wallet_for(request)
    item = get_object_or_404(read.transaction_queryset(owner), pk=pk)
    return Response(
        {**read.operation_data(item, owner), "current_balance": owner.account.balance}
    )


@extend_schema(responses={(200, "application/pdf"): bytes})
@api_view(["GET"])
def receipt(request, pk):
    owner = wallet_for(request)
    entry = get_object_or_404(
        read.transaction_queryset(owner), pk=pk, status__in=["SUCCEEDED", "REVERSED"]
    )
    item = read.operation_data(entry, owner)
    buffer = BytesIO()
    document = canvas.Canvas(buffer, pagesize=A4)
    document.setTitle(f"LedgerPay — {entry.reference}")
    document.setFont("Helvetica-Bold", 26)
    document.drawString(52, 778, "LedgerPay")
    document.setFont("Helvetica-Bold", 12)
    document.drawString(52, 746, "SIMULATION — aucun mouvement d'argent réel")
    document.setFont("Helvetica", 12)
    lines = [
        f"Référence : {entry.reference}",
        f"Opération : {read.TYPE_LABELS[entry.kind]}",
        f"Montant : {entry.amount:,} XAF".replace(",", " "),
        "Frais : 0 XAF",
        f"Statut : {'Compensée' if entry.status == 'REVERSED' else 'Réussie'}",
        f"Date : {timezone.localtime(entry.completed_at):%d/%m/%Y %H:%M %Z}",
        f"Contrepartie : {item['counterparty']}",
        f"Solde après exécution : {item['after']:,} XAF".replace(",", " "),
    ]
    for index, line in enumerate(lines):
        document.drawString(52, 700 - index * 25, line)
    document.save()
    buffer.seek(0)
    return FileResponse(
        buffer, as_attachment=True, filename=f"ledgerpay-{entry.reference}.pdf"
    )


def csv_cell(value):
    value = str(value or "")
    return (
        "'" + value
        if value.lstrip().startswith(("=", "+", "-", "@"))
        or value.startswith(("\t", "\r", "\n"))
        else value
    )


@extend_schema(parameters=[forms.HistoryFilters], responses={(200, "text/csv"): str})
@api_view(["GET"])
def export_csv(request):
    owner = wallet_for(request)
    entries = read.history_filters(
        read.transaction_queryset(owner), request.query_params, export=True
    )
    records = list(entries[:5001])
    if len(records) > 5000:
        raise ValidationError(
            {"start": "Réduisez la période pour exporter au maximum 5 000 lignes."}
        )
    response = HttpResponse(
        content_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="ledgerpay-transactions.csv"',
        },
    )
    writer = csv.writer(response)
    writer.writerow(["référence", "date", "type", "statut", "montant XAF", "motif"])
    for entry in records:
        writer.writerow(
            [
                entry.reference,
                timezone.localtime(entry.created_at).isoformat(),
                entry.kind,
                entry.status,
                entry.amount,
                csv_cell(entry.note),
            ]
        )
    return response
