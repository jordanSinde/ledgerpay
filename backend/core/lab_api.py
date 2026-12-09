from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.decorators import api_view
from rest_framework.response import Response

from .admin_api import require
from .api import data, paginated
from .http import error
from .lab import SCENARIOS, queue_run, sandbox_configured
from .models import LabRun
from .serializers import StrictInteger


class ScenarioInput(serializers.Serializer):
    scenario = serializers.ChoiceField(choices=SCENARIOS)
    requests = StrictInteger(min_value=1, max_value=100, required=False)
    amount = StrictInteger(min_value=1, max_value=1_000_000, required=False)
    balance = StrictInteger(min_value=1, max_value=1_000_000, required=False)

    def validate(self, attrs):
        if attrs["scenario"] != "double_spend" and len(attrs) > 1:
            raise serializers.ValidationError(
                "Seule la double dépense accepte des paramètres."
            )
        return attrs


def run_data(item):
    return {
        "id": item.pk,
        "scenario": item.scenario,
        "parameters": item.parameters,
        "status": item.status,
        "result": item.result,
        "created_at": item.created_at,
        "finished_at": item.finished_at,
    }


@extend_schema(methods=["POST"], request=ScenarioInput, responses={202: dict})
@extend_schema(methods=["GET"], responses=dict)
@api_view(["GET", "POST"])
def runs(request):
    require(request, "use_lab")
    if not sandbox_configured():
        return error("lab_disabled", 503)
    if request.method == "GET":
        return paginated(
            request,
            LabRun.objects.filter(actor=request.user).order_by("-created_at"),
            run_data,
        )
    fields = data(ScenarioInput, request)
    item = queue_run(request.user, fields.pop("scenario"), fields)
    return Response(run_data(item), status=202)


@extend_schema(responses=dict)
@api_view(["GET"])
def detail(request, pk):
    require(request, "use_lab")
    if not sandbox_configured():
        return error("lab_disabled", 503)
    return Response(run_data(get_object_or_404(LabRun, pk=pk, actor=request.user)))
