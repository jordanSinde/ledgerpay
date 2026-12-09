from django.core.management.base import BaseCommand

from core.maintenance import reconcile


class Command(BaseCommand):
    help = (
        "Checks LedgerPay projections and journals in a consistent PostgreSQL snapshot."
    )

    def handle(self, **options):
        run = reconcile()
        self.stdout.write(
            f"Report {run.pk}. Accounts: {run.accounts}. Journals: {run.journals}. Anomalies: {len(run.anomalies)}."
        )
