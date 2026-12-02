from drf_spectacular.extensions import OpenApiAuthenticationExtension
from drf_spectacular.openapi import AutoSchema
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse
from rest_framework import serializers


class ErrorSerializer(serializers.Serializer):
    code = serializers.CharField()
    message = serializers.CharField()
    details = serializers.JSONField(required=False)


class SessionScheme(OpenApiAuthenticationExtension):
    target_class = "events.api_errors.CookieAuthentication"
    name = "sessionCookie"

    def get_security_definition(self, auto_schema):
        return {"type": "apiKey", "in": "cookie", "name": "sessionid"}


class CookieSchema(AutoSchema):
    def get_override_parameters(self):
        parameters = super().get_override_parameters()
        if self.method in {"POST", "PUT", "PATCH", "DELETE"}:
            return [
                *parameters,
                OpenApiParameter(
                    "X-CSRFToken", str, OpenApiParameter.HEADER, required=True,
                    description="Поле csrf_token из GET /api/v1/auth/csrf/. После входа токен обновляется.",
                ),
            ]
        return parameters


ERRORS = {
    400: OpenApiResponse(ErrorSerializer, "Некорректные данные."),
    401: OpenApiResponse(ErrorSerializer, "Требуется сессия или неверные учётные данные."),
    403: OpenApiResponse(ErrorSerializer, "Недостаточно прав или ошибка CSRF."),
    404: OpenApiResponse(ErrorSerializer, "Ресурс отсутствует или недоступен текущему пользователю."),
    409: OpenApiResponse(ErrorSerializer, "Операция конфликтует с состоянием ресурса."),
    429: OpenApiResponse(ErrorSerializer, "Слишком много попыток. Учитывайте Retry-After."),
    503: OpenApiResponse(ErrorSerializer, "Хранилище временно недоступно."),
}


def responses(success, *errors, status=200):
    return {status: success, **{code: ERRORS[code] for code in errors}, 503: ERRORS[503]}
