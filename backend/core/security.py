import re
from datetime import timedelta

from django.contrib.auth.hashers import check_password, make_password
from django.db import transaction
from django.utils import timezone

from .finance import DomainError, digest
from .models import Pin, RateBucket, User


def normalize_phone(value):
    value = re.sub(r"[\s()\-]", "", value.strip())
    if value.startswith("00"):
        value = "+" + value[2:]
    if re.fullmatch(r"6[0-9]{8}", value):
        value = "+237" + value
    if not re.fullmatch(r"\+[1-9][0-9]{7,14}", value):
        raise ValueError
    return value


@transaction.atomic
def rate_limit(scope, identifier, maximum, seconds):
    now = timezone.now()
    bucket, _ = RateBucket.objects.select_for_update().get_or_create(
        pk=digest(f"{scope}:{identifier}"),
        defaults={"start": now},
    )
    if bucket.start <= now - timedelta(seconds=seconds):
        bucket.start, bucket.count = now, 0
    if bucket.count >= maximum:
        raise DomainError("rate_limited", 429)
    bucket.count += 1
    bucket.save(update_fields=["start", "count"])


@transaction.atomic
def configure_pin(user, pin, password):
    account = User.objects.select_for_update().get(pk=user.pk)
    if not account.check_password(password):
        raise DomainError("wrong_password", 403)
    Pin.objects.update_or_create(
        user=user,
        defaults={"digest": make_password(pin), "attempts": 0, "locked_until": None},
    )


def verify_pin(user, candidate):
    with transaction.atomic():
        record = Pin.objects.select_for_update().filter(user=user).first()
        if record is None:
            return "pin_required", 403, 0
        now = timezone.now()
        if record.locked_until and record.locked_until > now:
            return (
                "pin_locked",
                429,
                int((record.locked_until - now).total_seconds()) + 1,
            )
        if record.locked_until:
            record.attempts, record.locked_until = 0, None
        if check_password(candidate, record.digest):
            record.attempts = 0
            result = ("", 200, 0)
        else:
            record.attempts += 1
            result = ("invalid_pin", 403, 0)
            if record.attempts >= 5:
                record.locked_until = now + timedelta(minutes=5)
                result = ("pin_locked", 429, 300)
        record.save(update_fields=["attempts", "locked_until"])
        return result
