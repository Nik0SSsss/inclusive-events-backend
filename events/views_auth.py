from binascii import Error as BinaryDecodeError

from django.conf import settings
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.forms import PasswordResetForm, SetPasswordForm
from django.contrib.auth.tokens import default_token_generator
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from django.middleware.csrf import get_token
from django.utils.http import urlsafe_base64_decode
from drf_spectacular.utils import extend_schema
from rest_framework.exceptions import AuthenticationFailed, ValidationError
from rest_framework.response import Response

from .api_errors import Conflict
from .models import User
from .schema import responses
from .serializers import (
    ConfirmResetInput, CsrfSerializer, EmptyInput, LoginInput, ResetInput, SignedInSerializer, SignupInput,
    UserSerializer,
)
from .views_base import ApiView, PublicApiView, ThrottledPublicApiView


class CsrfView(PublicApiView):
    @extend_schema(tags=["Аккаунт"], responses=responses(CsrfSerializer))
    def get(self, request):
        return Response({"csrf_token": get_token(request)})


class SignupView(ThrottledPublicApiView):
    serializer_class = SignupInput
    throttle_scope = "signup"

    @extend_schema(tags=["Аккаунт"], responses=responses(UserSerializer, 400, 403, 409, 429, status=201))
    def post(self, request):
        data = self.data_from()
        try:
            with transaction.atomic():
                user = User.objects.create_user(**data)
        except IntegrityError as exc:
            email = User.objects.normalize_email(data["email"])
            if User.objects.filter(email__iexact=email).exists():
                raise Conflict("email_in_use", "Этот адрес уже используется.") from exc
            raise
        return Response(self.serialize(user, UserSerializer), status=201)


class LoginView(ThrottledPublicApiView):
    serializer_class = LoginInput
    throttle_scope = "login"

    def get_authenticate_header(self, request):
        return "Session"

    @extend_schema(tags=["Аккаунт"], responses=responses(SignedInSerializer, 400, 401, 403, 429))
    def post(self, request):
        data = self.data_from()
        user = authenticate(request, email=User.objects.normalize_email(data["email"]), password=data["password"])
        if user is None:
            raise AuthenticationFailed("Неверный email или пароль.", code="invalid_credentials")
        login(request, user)
        return Response({**self.serialize(user, UserSerializer), "csrf_token": get_token(request)})


class LogoutView(ApiView):
    @extend_schema(tags=["Аккаунт"], request=None, responses=responses(None, 401, 403, status=204))
    def post(self, request):
        self.data_from(EmptyInput)
        logout(request)
        return Response(status=204)


class MeView(ApiView):
    serializer_class = UserSerializer

    @extend_schema(tags=["Аккаунт"], responses=responses(UserSerializer, 401))
    def get(self, request):
        return Response(self.serialize(request.user))


class ResetView(ThrottledPublicApiView):
    serializer_class = ResetInput
    throttle_scope = "reset"

    @extend_schema(tags=["Аккаунт"], responses=responses(None, 400, 403, 429, status=204))
    def post(self, request):
        data = self.data_from()
        form = PasswordResetForm({"email": User.objects.normalize_email(data["email"])})
        if not form.is_valid():
            raise ValidationError(form.errors.get_json_data())
        form.save(
            domain_override="localhost",
            subject_template_name="events/reset_subject.txt",
            email_template_name="events/reset_email.txt",
            extra_email_context={"frontend_url": settings.FRONTEND_URL},
        )
        return Response(status=204)


class ConfirmResetView(ThrottledPublicApiView):
    serializer_class = ConfirmResetInput
    throttle_scope = "confirm"

    @extend_schema(tags=["Аккаунт"], responses=responses(None, 400, 403, 429, status=204))
    @transaction.atomic
    def post(self, request):
        data = self.data_from()
        try:
            uid = urlsafe_base64_decode(data["uid"]).decode("ascii")
            user = User.objects.select_for_update().get(pk=uid, is_active=True)
        except (ValueError, OverflowError, TypeError, BinaryDecodeError, DjangoValidationError, User.DoesNotExist):
            user = None
        if not user or not default_token_generator.check_token(user, data["token"]):
            raise ValidationError({"token": ["Ссылка недействительна или срок её действия истёк."]})
        form = SetPasswordForm(user, {"new_password1": data["new_password"], "new_password2": data["new_password"]})
        if not form.is_valid():
            raise ValidationError({"new_password": list(form.errors.get("new_password2", []))})
        form.save()
        return Response(status=204)
