from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as PasswordError
from rest_framework import serializers

from .models import Operation, User
from .security import normalize_phone


class Person(serializers.Serializer):
    first_name = serializers.CharField(max_length=80)
    last_name = serializers.CharField(max_length=80)
    email = serializers.EmailField(max_length=254)
    phone = serializers.CharField(max_length=32)

    def validate_phone(self, value):
        try:
            return normalize_phone(value)
        except ValueError:
            raise serializers.ValidationError(
                "Saisissez un numéro de téléphone valide."
            ) from None

    def validate_email(self, value):
        return value.lower()


class PasswordField(serializers.CharField):
    def __init__(self, **kwargs):
        super().__init__(
            max_length=128, trim_whitespace=False, write_only=True, **kwargs
        )


class LoginInput(serializers.Serializer):
    email = serializers.EmailField()
    password = PasswordField()


class RegisterInput(Person):
    password = PasswordField()
    confirmation = PasswordField()

    def validate(self, attrs):
        if attrs["password"] != attrs.pop("confirmation"):
            raise serializers.ValidationError(
                {"confirmation": "Les mots de passe diffèrent."}
            )
        strong_password(
            attrs["password"],
            User(**{k: v for k, v in attrs.items() if k != "password"}),
        )
        return attrs


def strong_password(password, user):
    try:
        validate_password(password, user)
    except PasswordError as exc:
        raise serializers.ValidationError({"password": exc.messages}) from exc


class ProfileInput(Person):
    current_password = PasswordField()


class ChangePassword(serializers.Serializer):
    current_password = PasswordField()
    password = PasswordField()


class PinField(serializers.RegexField):
    def __init__(self):
        super().__init__(
            r"\A[0-9]{6}\Z",
            trim_whitespace=False,
            write_only=True,
            error_messages={"invalid": "Le PIN doit comporter six chiffres."},
        )


class PinInput(serializers.Serializer):
    pin = PinField()


class SetPin(PinInput):
    current_password = PasswordField()


class StrictInteger(serializers.IntegerField):
    def to_internal_value(self, data):
        if type(data) is not int:
            self.fail("invalid")
        return super().to_internal_value(data)


class DraftInput(serializers.Serializer):
    kind = serializers.ChoiceField(choices=["DEPOSIT", "TRANSFER", "WITHDRAW"])
    amount = StrictInteger(
        min_value=settings.OPERATION_MIN, max_value=settings.OPERATION_MAX
    )
    destination = serializers.CharField(required=False, max_length=300)
    note = serializers.CharField(
        required=False, allow_blank=True, max_length=140, default=""
    )

    def validate(self, attrs):
        if ("destination" in attrs) != (attrs["kind"] == Operation.Kind.TRANSFER):
            raise serializers.ValidationError(
                {"destination": "Sélectionnez un bénéficiaire pour un transfert."}
            )
        return attrs


class ReasonInput(serializers.Serializer):
    reason = serializers.CharField(max_length=140)


class ReverseInput(ReasonInput):
    current_password = PasswordField()


class HistoryFilters(serializers.Serializer):
    reference = serializers.RegexField(
        r"\A[0-9a-fA-F-]+\Z", max_length=36, required=False
    )
    kind = serializers.ChoiceField(choices=Operation.Kind, required=False)
    status = serializers.ChoiceField(choices=Operation.Status, required=False)
    start = serializers.DateField(required=False)
    end = serializers.DateField(required=False)
    minimum = serializers.IntegerField(min_value=1, max_value=1_000_000, required=False)
    maximum = serializers.IntegerField(min_value=1, max_value=1_000_000, required=False)

    def validate(self, attrs):
        if "start" in attrs and "end" in attrs and attrs["start"] > attrs["end"]:
            raise serializers.ValidationError(
                {"end": "La date de fin précède la date de début."}
            )
        if attrs.get("minimum", 1) > attrs.get("maximum", 1_000_000):
            raise serializers.ValidationError(
                {"maximum": "Le maximum est inférieur au minimum."}
            )
        return attrs
