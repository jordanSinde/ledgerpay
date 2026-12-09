from time import sleep

from django.core.management.base import BaseCommand, CommandError

from core.lab import run_next, sandbox_configured


class Command(BaseCommand):
    help = "Processes queued financial integrity scenarios in a dedicated sandbox database."

    def add_arguments(self, parser):
        parser.add_argument("--watch", action="store_true")

    def handle(self, **options):
        if not sandbox_configured():
            raise CommandError(
                "Enable the lab and configure a PostgreSQL database with a different name."
            )
        try:
            while True:
                if not run_next():
                    if not options["watch"]:
                        return
                    sleep(2)
        except KeyboardInterrupt:
            return
