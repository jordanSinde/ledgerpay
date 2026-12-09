from time import sleep

from django.core.management.base import BaseCommand
from django.db import close_old_connections

from core.maintenance import process_one


class Command(BaseCommand):
    help = "Processes eligible local notification outbox events."

    def add_arguments(self, parser):
        parser.add_argument("--watch", action="store_true")

    def handle(self, **options):
        try:
            while True:
                close_old_connections()
                if not process_one():
                    if not options["watch"]:
                        return
                    sleep(2)
        except KeyboardInterrupt:
            return
