import logging
import uuid

from django.db import DatabaseError
from django.http import Http404, JsonResponse
from django.utils.cache import add_never_cache_headers
from rest_framework.authentication import SessionAuthentication
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from .finance import MESSAGES, DomainError

log = logging.getLogger(__name__)
MESSAGES.update(
    {
        "invalid_pin": "Le code PIN est incorrect.",
        "pin_locked": "Code PIN temporairement verrouillé.",
        "pin_required": "Configurez votre code PIN avant de confirmer.",
        "wrong_password": "Le mot de passe saisi est incorrect.",
        "rate_limited": "Trop de tentatives. Réessayez dans quelques instants.",
        "credentials": "Identifiants incorrects.",
        "csrf": "La session a expiré. Actualisez la page.",
        "not_found": "Cet élément est introuvable.",
        "unavailable": "Service temporairement indisponible. Vérifiez le statut avant de réessayer.",
        "lab_disabled": "Laboratoire désactivé. Configurez ENABLE_LAB et une base PostgreSQL distincte.",
        "lab_busy": "Une exécution est déjà en cours.",
    }
)


def private_api(get_response):
    def apply(request):
        response = get_response(request)
        if request.path.startswith("/api/v1/"):
            add_never_cache_headers(response)
        return response

    return apply


class SessionAuth(SessionAuthentication):
    def authenticate_header(self, request):
        return "Session"


def error(code, status, fields=None):
    body = {
        "code": code,
        "message": MESSAGES.get(code, "Vérifiez les informations saisies."),
    }
    if fields:
        body["fields"] = fields
    return Response(body, status=status)


def csrf_failure(request, reason=""):
    return JsonResponse({"code": "csrf", "message": MESSAGES["csrf"]}, status=403)


def exception_handler(exc, context):
    from rest_framework.views import exception_handler as drf_handler

    if isinstance(exc, DomainError):
        return error(exc.code, exc.status)
    if isinstance(exc, Http404):
        return error("not_found", 404)
    if isinstance(exc, DatabaseError):
        request_id = uuid.uuid4().hex
        log.error("Database error %s (%s)", request_id, type(exc).__name__)
        response = error("unavailable", 503)
        response.data["request_id"] = request_id
        return response
    response = drf_handler(exc, context)
    if response is None:
        request_id = uuid.uuid4().hex
        log.error("API error %s (%s)", request_id, type(exc).__name__)
        response = error("unavailable", 503)
        response.data["request_id"] = request_id
        return response
    if isinstance(exc, ValidationError):
        return error("validation", 400, response.data)
    detail = response.data.get("detail", "") if isinstance(response.data, dict) else ""
    return Response(
        {"code": getattr(detail, "code", "error"), "message": str(detail)},
        status=response.status_code,
    )
