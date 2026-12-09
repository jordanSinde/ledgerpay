import os

import dj_database_url
import psycopg
from django.conf import settings
from django.core.management import BaseCommand, CommandError
from django.db import connections, transaction

from core.lab import QUEUE_LOCK, WORKER_LOCK, sandbox_configured
from core.models import LabRun


class Command(BaseCommand):
    help = "Clears fixtures from the configured sandbox while retaining main database reports."

    def add_arguments(self, parser):
        parser.add_argument("--confirm", action="store_true")

    def handle(self, confirm, **options):
        if not confirm or not sandbox_configured():
            raise CommandError("Enable a separate sandbox and pass --confirm.")
        main = connections["default"]
        sandbox = dj_database_url.parse(settings.LAB_DATABASE_URL)
        with (
            transaction.atomic(),
            main.cursor() as guard,
            psycopg.connect(settings.LAB_DATABASE_URL) as verification,
        ):
            guard.execute("SELECT pg_try_advisory_lock(%s)", [WORKER_LOCK])
            if not guard.fetchone()[0]:
                raise CommandError("Stop the lab worker before resetting the sandbox.")
            try:
                guard.execute("SELECT pg_advisory_xact_lock(%s)", [QUEUE_LOCK])
                if LabRun.objects.filter(status__in=["running", "queued"]).exists():
                    raise CommandError(
                        "Complete queued and running scenarios before resetting the sandbox."
                    )
                with verification.cursor() as cursor:
                    cursor.execute("SELECT current_database()")
                    actual = cursor.fetchone()[0]
                if actual != sandbox["NAME"] or actual == main.settings_dict["NAME"]:
                    raise CommandError(
                        "The connected database is not the configured sandbox."
                    )
                self.reset(sandbox["NAME"])
            finally:
                guard.execute("SELECT pg_advisory_unlock(%s)", [WORKER_LOCK])

    def reset(self, expected_database):
        import subprocess
        import sys

        env = {
            **os.environ,
            "DATABASE_URL": settings.LAB_DATABASE_URL,
            "ENABLE_LAB": "false",
        }
        commands = [
            ["flush", "--noinput"],
            [
                "shell",
                "-c",
                "from core.models import Account; "
                "Account.objects.get_or_create(kind=Account.Kind.SIMULATION)",
            ],
        ]
        for command in commands:
            subprocess.run(
                [sys.executable, str(settings.BASE_DIR / "manage.py"), *command],
                env=env,
                check=True,
                timeout=30,
            )
        self.stdout.write(f"Sandbox {expected_database} cleared.")
