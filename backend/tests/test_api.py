import uuid

from django.contrib.auth.models import Permission
from django.db import connection
from rest_framework.test import APIClient

from core import finance
from core.models import Account, LabRun, User
from core.security import configure_pin

PREFIX = "/api/v1"
PASSWORD = "Circuit-Prairie-728!"
PIN = "963580"


def post(client, path, body, **kwargs):
    return client.post(PREFIX + path, body, format="json", **kwargs)


def login(client, email, enforce=False):
    headers = {}
    if enforce:
        assert client.get(PREFIX + "/auth/csrf/").status_code == 200
        headers["HTTP_X_CSRFTOKEN"] = client.cookies["csrftoken"].value
    return post(
        client, "/auth/login/", {"email": email, "password": PASSWORD}, **headers
    )


def test_session_csrf_registration_and_uniqueness():
    client = APIClient(enforce_csrf_checks=True)
    body = {
        "first_name": "Alice",
        "last_name": "Démo",
        "phone": "699 000 333",
        "email": "Alice@Example.Test",
        "password": PASSWORD,
        "confirmation": PASSWORD,
    }
    assert post(client, "/auth/register/", body).status_code == 403
    client.get(PREFIX + "/auth/csrf/")
    header = {"HTTP_X_CSRFTOKEN": client.cookies["csrftoken"].value}
    created = post(client, "/auth/register/", body, **header)
    assert created.status_code == 201, created.data
    assert User.objects.get().email == "alice@example.test"
    assert User.objects.get().phone == "+237699000333"
    assert client.get(PREFIX + "/wallet/").data["balance"] == 0
    assert client.cookies["sessionid"]["httponly"]
    assert post(client, "/auth/logout/", {}).status_code == 403
    assert (
        post(
            client,
            "/auth/logout/",
            {},
            HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value,
        ).status_code
        == 204
    )
    assert client.get(PREFIX + "/me/").status_code == 401
    dupe = post(
        client,
        "/auth/register/",
        body,
        HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value,
    )
    assert dupe.status_code == 409 and Account.objects.count() == 2


def test_pins_session_rotation_and_revoke(clients):
    alice, bob = clients
    first, second, other = APIClient(), APIClient(), APIClient()
    for client, user in ((first, alice), (second, alice), (other, bob)):
        assert login(client, user.email).status_code == 200
    sessions = first.get(PREFIX + "/me/sessions/").data
    own_other_id = next(item["id"] for item in sessions if not item["current"])
    assert other.delete(PREFIX + f"/me/sessions/{own_other_id}/").status_code == 404
    assert first.delete(PREFIX + f"/me/sessions/{own_other_id}/").status_code == 204
    assert second.get(PREFIX + "/me/").status_code == 401
    assert (
        post(first, "/me/pin/", {"pin": PIN, "current_password": "wrong"}).status_code
        == 403
    )
    assert (
        post(first, "/me/pin/", {"pin": PIN, "current_password": PASSWORD}).status_code
        == 204
    )
    assert first.get(PREFIX + "/me/").data["pin_set"] is True
    assert login(second, alice.email).status_code == 200
    assert (
        post(
            first,
            "/me/password/",
            {"current_password": PASSWORD, "password": "New-Demo-Pass-267!"},
        ).status_code
        == 204
    )
    assert first.get(PREFIX + "/me/").status_code == 200
    assert second.get(PREFIX + "/me/").status_code == 401


def test_operation_recovery_privacy_pdf_and_csv(clients):
    alice, bob = clients
    configure_pin(alice, PIN, PASSWORD)
    left, right = APIClient(), APIClient()
    left.force_login(alice)
    right.force_login(bob)
    assert (
        post(left, "/operations/", {"kind": "DEPOSIT", "amount": "1000"}).status_code
        == 400
    )
    drafted = post(
        left, "/operations/", {"kind": "DEPOSIT", "amount": 1000, "note": " =2+2"}
    ).data
    key = {"HTTP_IDEMPOTENCY_KEY": str(uuid.uuid4())}
    path = f"/operations/{drafted['id']}/confirm/"
    assert right.get(PREFIX + f"/operations/{drafted['id']}/").status_code == 404
    assert post(left, path, {"pin": "000000"}, **key).status_code == 403
    succeeded = post(left, path, {"pin": PIN}, **key)
    assert succeeded.status_code == 200
    assert (
        left.get(PREFIX + f"/operations/{drafted['id']}/").data["reference"]
        == succeeded.data["reference"]
    )
    assert post(left, path, {"pin": PIN}, **key).data["after"] == 1000
    receipt = f"/transactions/{drafted['id']}/receipt/"
    assert right.get(PREFIX + receipt).status_code == 404
    assert b"".join(left.get(PREFIX + receipt).streaming_content).startswith(b"%PDF")
    csv = left.get(PREFIX + "/transactions/export/")
    assert csv.status_code == 200
    assert "'=2+2" in csv.content.decode()
    assert (
        left.get(PREFIX + "/transactions/export/?start=2000-01-01").status_code == 400
    )
    target = left.get(PREFIX + "/beneficiaries/lookup/", {"query": "699000002"}).data
    assert "id" not in target and "email" not in target
    transfer = post(
        left,
        "/operations/",
        {"kind": "TRANSFER", "amount": 250, "destination": target["selection"]},
    ).data
    assert (
        post(
            left,
            f"/operations/{transfer['id']}/confirm/",
            {"pin": PIN},
            HTTP_IDEMPOTENCY_KEY=str(uuid.uuid4()),
        ).status_code
        == 200
    )
    history = right.get(PREFIX + f"/transactions/{transfer['id']}/")
    assert (history.data["before"], history.data["after"]) == (0, 250)
    assert len(right.get(PREFIX + "/transactions/").data["results"]) == 1
    assert (
        left.get(
            PREFIX + f"/transactions/?reference={str(transfer['reference'])[:8]}"
        ).data["count"]
        == 1
    )
    assert left.get(PREFIX + "/wallet/summary/").data["outgoing"] == 250


def test_pin_rate_limit(clients):
    alice, _ = clients
    configure_pin(alice, PIN, PASSWORD)
    client = APIClient()
    client.force_login(alice)
    item = finance.draft(alice.wallet, "DEPOSIT", 1)
    key = {"HTTP_IDEMPOTENCY_KEY": str(uuid.uuid4())}
    path = f"/operations/{item.pk}/confirm/"
    for _ in range(4):
        assert post(client, path, {"pin": "111111"}, **key).status_code == 403
    assert post(client, path, {"pin": "111111"}, **key).status_code == 429
    response = post(client, path, {"pin": PIN}, **key)
    assert response.status_code == 429 and int(response["Retry-After"]) > 0


def test_admin_permissions_and_lab_guards(clients, settings):
    alice, _ = clients
    alice.is_staff = True
    alice.save(update_fields=["is_staff"])
    client = APIClient()
    client.force_login(alice)
    assert client.get(PREFIX + "/admin/wallets/").status_code == 403
    alice.user_permissions.add(Permission.objects.get(codename="use_lab"))
    settings.ENABLE_LAB = False
    assert post(client, "/lab/runs/", {"scenario": "double_spend"}).status_code == 503
    settings.ENABLE_LAB = True
    settings.LAB_DATABASE_URL = (
        "postgresql://localhost/" + connection.settings_dict["NAME"]
    )
    assert post(client, "/lab/runs/", {"scenario": "double_spend"}).status_code == 503
    settings.LAB_DATABASE_URL = "postgresql://localhost/explicit_sandbox"
    assert (
        post(
            client, "/lab/runs/", {"scenario": "double_spend", "requests": 101}
        ).status_code
        == 400
    )
    result = post(client, "/lab/runs/", {"scenario": "double_spend"})
    assert result.status_code == 202 and LabRun.objects.count() == 1
    assert post(client, "/lab/runs/", {"scenario": "rollback"}).status_code == 409
