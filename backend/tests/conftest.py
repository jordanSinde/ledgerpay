import pytest

from core.finance import register
from core.models import Account


@pytest.fixture(autouse=True)
def test_configuration(settings, transactional_db):
    settings.PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
    Account.objects.get_or_create(kind=Account.Kind.SIMULATION)


@pytest.fixture
def clients():
    return (
        register(
            email="alice@example.test",
            password="Circuit-Prairie-728!",
            first_name="Alice",
            last_name="Démo",
            phone="+237699000001",
        ),
        register(
            email="bob@example.test",
            password="Circuit-Prairie-728!",
            first_name="Bob",
            last_name="Démo",
            phone="+237699000002",
        ),
    )
