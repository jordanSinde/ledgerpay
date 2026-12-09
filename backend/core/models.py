import uuid

from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.db import models
from django.db.models import Q

SAFE_AMOUNT = 9_007_199_254_740_991


class UserManager(BaseUserManager):
    use_in_migrations = True

    def create_user(self, email, password=None, **fields):
        user = self.model(email=email.strip().lower(), **fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password, **fields):
        fields.update(is_staff=True, is_superuser=True)
        return self.create_user(email, password, **fields)


class User(AbstractUser):
    username = None
    email = models.EmailField(unique=True)
    phone = models.CharField(max_length=16, unique=True, null=True)
    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = []
    objects = UserManager()


class Pin(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE)
    digest = models.CharField(max_length=128)
    attempts = models.PositiveSmallIntegerField(default=0)
    locked_until = models.DateTimeField(null=True)


class LoginSession(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    session = models.OneToOneField("sessions.Session", on_delete=models.CASCADE)
    created_at = models.DateTimeField(auto_now_add=True)


class RateBucket(models.Model):
    key = models.CharField(max_length=64, primary_key=True)
    start = models.DateTimeField()
    count = models.PositiveIntegerField(default=0)


class Account(models.Model):
    class Kind(models.TextChoices):
        WALLET = "WALLET"
        SIMULATION = "SIMULATION"

    kind = models.CharField(max_length=12, choices=Kind)
    balance = models.BigIntegerField(default=0)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(balance__gte=0, balance__lte=SAFE_AMOUNT),
                name="account_safe_balance",
            ),
            models.CheckConstraint(
                condition=Q(kind__in=["WALLET", "SIMULATION"]),
                name="account_kind_valid",
            ),
            models.UniqueConstraint(
                fields=["kind"],
                condition=Q(kind="SIMULATION"),
                name="single_simulation_account",
            ),
        ]


class Wallet(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.OneToOneField(User, on_delete=models.PROTECT)
    account = models.OneToOneField(Account, on_delete=models.PROTECT)
    suspended = models.BooleanField(default=False)

    class Meta:
        permissions = [
            ("view_financial_data", "Can view financial data"),
            ("suspend_wallet", "Can suspend or reactivate wallets"),
            ("reverse_transaction", "Can reverse transactions"),
            ("run_reconciliation", "Can run reconciliation"),
            ("view_audit", "Can view sensitive audit trail"),
            ("use_lab", "Can use the financial integrity lab"),
        ]


class Operation(models.Model):
    class Kind(models.TextChoices):
        DEPOSIT = "DEPOSIT"
        TRANSFER = "TRANSFER"
        WITHDRAW = "WITHDRAW"
        REVERSAL = "REVERSAL"

    class Status(models.TextChoices):
        PENDING = "PENDING"
        SUCCEEDED = "SUCCEEDED"
        FAILED = "FAILED"
        REVERSED = "REVERSED"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    reference = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    owner = models.ForeignKey(
        Wallet, on_delete=models.PROTECT, related_name="operations"
    )
    recipient = models.ForeignKey(
        Wallet, null=True, on_delete=models.PROTECT, related_name="received"
    )
    kind = models.CharField(max_length=8, choices=Kind)
    status = models.CharField(max_length=9, choices=Status, default=Status.PENDING)
    amount = models.BigIntegerField()
    note = models.CharField(max_length=140, blank=True)
    failure = models.CharField(max_length=40, blank=True)
    original = models.OneToOneField(
        "self", null=True, on_delete=models.PROTECT, related_name="reversal"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True)

    class Meta:
        indexes = [
            models.Index(fields=["status", "-created_at"]),
            models.Index(fields=["owner", "-created_at"]),
            models.Index(fields=["recipient", "-created_at"]),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(amount__gt=0, amount__lte=1_000_000),
                name="operation_amount_range",
            ),
            models.CheckConstraint(
                condition=~Q(owner=models.F("recipient")),
                name="operation_distinct_wallets",
            ),
            models.CheckConstraint(
                condition=(
                    Q(kind="TRANSFER", recipient__isnull=False, original__isnull=True)
                    | Q(
                        kind__in=["DEPOSIT", "WITHDRAW"],
                        recipient__isnull=True,
                        original__isnull=True,
                    )
                    | Q(kind="REVERSAL", original__isnull=False)
                ),
                name="operation_valid_kind_parties",
            ),
            models.CheckConstraint(
                condition=(
                    Q(status="PENDING", completed_at__isnull=True, failure="")
                    | Q(
                        status__in=["SUCCEEDED", "REVERSED"],
                        completed_at__isnull=False,
                        failure="",
                    )
                    | (Q(status="FAILED", completed_at__isnull=False) & ~Q(failure=""))
                ),
                name="operation_valid_status",
            ),
        ]


class Journal(models.Model):
    operation = models.OneToOneField(Operation, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)


class Posting(models.Model):
    journal = models.ForeignKey(
        Journal, on_delete=models.PROTECT, related_name="postings"
    )
    account = models.ForeignKey(Account, on_delete=models.PROTECT)
    debit = models.BooleanField()
    amount = models.BigIntegerField()

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(amount__gt=0), name="posting_positive"),
            models.UniqueConstraint(
                fields=["journal", "debit"], name="posting_unique_side"
            ),
            models.UniqueConstraint(
                fields=["journal", "account"], name="posting_distinct_account"
            ),
        ]


class BalanceSnapshot(models.Model):
    operation = models.ForeignKey(Operation, on_delete=models.PROTECT)
    wallet = models.ForeignKey(Wallet, on_delete=models.PROTECT)
    before = models.BigIntegerField()
    after = models.BigIntegerField()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["operation", "wallet"], name="snapshot_wallet_operation"
            ),
            models.CheckConstraint(
                condition=Q(before__gte=0, after__gte=0), name="snapshot_nonnegative"
            ),
        ]


class Idempotency(models.Model):
    actor = models.ForeignKey(User, on_delete=models.PROTECT)
    key = models.CharField(max_length=64)
    operation = models.ForeignKey(Operation, on_delete=models.PROTECT)
    fingerprint = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["actor", "key"], name="idempotency_actor_key"
            )
        ]


class Favorite(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    wallet = models.ForeignKey(Wallet, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "wallet"], name="favorite_unique")
        ]


class AuditEvent(models.Model):
    actor = models.ForeignKey(User, null=True, on_delete=models.PROTECT)
    action = models.CharField(max_length=40)
    target = models.CharField(max_length=40)
    outcome = models.CharField(max_length=24, default="SUCCEEDED")
    reason = models.CharField(max_length=240, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)


class Outbox(models.Model):
    event_key = models.CharField(max_length=100, unique=True)
    operation = models.ForeignKey(Operation, on_delete=models.PROTECT)
    user = models.ForeignKey(User, on_delete=models.PROTECT)
    state = models.CharField(max_length=12, default="pending", db_index=True)
    due_at = models.DateTimeField()
    lease = models.UUIDField(null=True)
    attempts = models.PositiveSmallIntegerField(default=0)


class ReconciliationRun(models.Model):
    started_at = models.DateTimeField()
    finished_at = models.DateTimeField(auto_now_add=True)
    accounts = models.PositiveIntegerField()
    journals = models.PositiveIntegerField()
    anomalies = models.JSONField(default=list)


class LabRun(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    actor = models.ForeignKey(User, on_delete=models.PROTECT)
    scenario = models.CharField(max_length=30)
    parameters = models.JSONField(default=dict)
    status = models.CharField(max_length=12, default="queued")
    result = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True)
    finished_at = models.DateTimeField(null=True)
