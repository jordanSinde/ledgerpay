from django.conf import settings
from drf_spectacular.extensions import OpenApiAuthenticationExtension
from drf_spectacular.openapi import AutoSchema


class LedgerSchema(AutoSchema):
    def get_operation_id(self):
        operation_id = super().get_operation_id()
        if (
            self.method == "GET"
            and self.path.endswith("}/")
            and operation_id.endswith("_retrieve")
        ):
            return operation_id.removesuffix("_retrieve") + "_detail"
        return operation_id


class SessionScheme(OpenApiAuthenticationExtension):
    target_class = "core.http.SessionAuth"
    name = "ledgerpaySession"

    def get_security_definition(self, auto_schema):
        return {"type": "apiKey", "in": "cookie", "name": settings.SESSION_COOKIE_NAME}
