import json
import os
import uuid

from django.core.management.base import BaseCommand, CommandError
from django.db import connection

from core.lab import SCENARIOS, scenario_result


class Command(BaseCommand):
    help = "Internal process for a scenario in the dedicated PostgreSQL sandbox."

    def add_arguments(self, parser):
        parser.add_argument("run_id", type=uuid.UUID)
        parser.add_argument("scenario", choices=SCENARIOS)
        parser.add_argument("parameters", type=json.loads)

    def handle(self, run_id, scenario, parameters, **options):
        main = os.getenv("LEDGERPAY_MAIN_DATABASE")
        with connection.cursor() as cursor:
            cursor.execute("SELECT current_database()")
            actual = cursor.fetchone()[0]
        if (
            os.getenv("LEDGERPAY_SANDBOX_TOKEN") != str(run_id)
            or not main
            or main == actual
        ):
            raise CommandError(
                "A separate sandbox database and worker invocation are required."
            )
        self.stdout.write(json.dumps(scenario_result(run_id, scenario, parameters)))
