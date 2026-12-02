import logging

from django.db import DatabaseError
from django.http import JsonResponse
from rest_framework.authentication import SessionAuthentication
from rest_framework.exceptions import APIException
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response

logger = logging.getLogger(__name__)


class CookieAuthentication(SessionAuthentication):
    def authenticate_header(self, request):
        return "Session"


class ApiPagination(PageNumberPagination):
    page_size_query_param = "page_size"
    max_page_size = 100


class Conflict(APIException):
    status_code = 409

    def __init__(self, code, message):
        super().__init__(detail=message, code=code)


def api_exception_handler(exc, context):
    from rest_framework.views import exception_handler

    response = exception_handler(exc, context)
    if response is None and isinstance(exc, DatabaseError):
        logger.error("API database operation failed (%s)", type(exc).__name__)
        return Response({
            "code": "storage_unavailable",
            "message": "Не удалось сохранить или получить данные. Повторите попытку позже.",
        }, status=503)
    if response is None:
        return None

    details = response.data
    if isinstance(details, dict) and set(details) == {"detail"}:
        error = details["detail"]
        response.data = {"code": getattr(error, "code", "error"), "message": str(error)}
    else:
        response.data = {
            "code": "validation_error",
            "message": "Проверьте поля запроса.",
            "details": details,
        }
    return response


def csrf_failure(request, reason=""):
    response = JsonResponse({
        "code": "csrf_failed",
        "message": "Обновите CSRF-токен и повторите запрос.",
    }, status=403)
    response["Cache-Control"] = "no-store"
    return response


def bad_request(request, exception):
    return JsonResponse({"code": "bad_request", "message": "Некорректный запрос."}, status=400)


def not_found(request, exception):
    return JsonResponse({"code": "not_found", "message": "Ресурс не найден."}, status=404)


def server_error(request):
    return JsonResponse({"code": "server_error", "message": "Внутренняя ошибка сервера."}, status=500)
