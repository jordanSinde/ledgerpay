import os
import re
import secrets

from django.conf import settings
from django.contrib.auth.models import Group, Permission
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from core import finance, security
from core.models import Operation, User


class Command(BaseCommand):
    help = "Creates local demo users and posts demo movements using the regular finance engine."

    def handle(self, **options):
        if not settings.ENABLE_DEMO_SEED:
            raise CommandError(
                "Set ENABLE_DEMO_SEED=true for the local development database."
            )
        password = os.getenv("DEMO_PASSWORD") or secrets.token_urlsafe(18)
        pin = os.getenv("DEMO_PIN") or f"{secrets.randbelow(1_000_000):06d}"
        if not re.fullmatch("[0-9]{6}", pin):
            raise CommandError("DEMO_PIN must contain six digits.")
        created = []
        with transaction.atomic():
            group, _ = Group.objects.get_or_create(name="Operations Admin")
            group.permissions.add(
                *Permission.objects.filter(
                    content_type__app_label="core",
                    codename__in=[
                        "view_financial_data",
                        "suspend_wallet",
                        "reverse_transaction",
                        "run_reconciliation",
                        "view_audit",
                        "use_lab",
                    ],
                )
            )
            users = []
            for index, name in enumerate(["Alice", "Bob", "Admin"]):
                email = f"demo.{name.lower()}@example.test"
                user = User.objects.filter(email=email).first()
                if user is None:
                    user = finance.register(
                        email=email,
                        password=password,
                        first_name=name,
                        last_name="Démo",
                        phone=f"+23769900000{index}",
                    )
                    security.configure_pin(user, pin, password)
                    created.append(email)
                users.append(user)

            alice, bob, admin = users
            admin.groups.add(group)
            for label, user, kind, amount, destination in [
                ("alice-deposit", alice, "DEPOSIT", 185_000, None),
                ("bob-deposit", bob, "DEPOSIT", 70_000, None),
                ("alice-bob", alice, "TRANSFER", 24_000, bob.wallet),
                ("bob-alice", bob, "TRANSFER", 12_000, alice.wallet),
                ("alice-withdraw", alice, "WITHDRAW", 20_000, None),
                ("alice-reversed", alice, "TRANSFER", 8_000, bob.wallet),
            ]:
                key = finance.demo_key(label)
                previous = finance.Idempotency.objects.filter(
                    actor=user, key=finance.digest(key)
                ).first()
                if previous is None:
                    op = finance.draft(
                        user.wallet,
                        kind,
                        amount,
                        destination,
                        "Mouvement de démonstration",
                    )
                    op = finance.confirm(op.pk, user, key)
                else:
                    op = previous.operation
                if op.status == Operation.Status.FAILED:
                    raise CommandError(f"Demo operation {label} failed: {op.failure}")
                if label == "alice-reversed":
                    finance.reverse(
                        op.pk,
                        admin,
                        finance.demo_key("demo-reversal"),
                        "Compensation de démonstration",
                    )
        if created:
            self.stdout.write(
                f"Comptes : {', '.join(created)}\nMot de passe : {password}\nPIN : {pin}"
            )
        else:
            self.stdout.write("Les comptes de démonstration existent déjà.")
