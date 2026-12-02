from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect
from rest_framework import generics, mixins
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import AllowAny
from rest_framework.throttling import ScopedRateThrottle

from .schema import CookieSchema


class ApiView(generics.GenericAPIView):
    schema = CookieSchema()
    allowed_roles = ()

    @method_decorator(csrf_protect)
    def dispatch(self, *args, **kwargs):
        response = super().dispatch(*args, **kwargs)
        response["Cache-Control"] = "no-store"
        return response

    def check_permissions(self, request):
        super().check_permissions(request)
        if self.allowed_roles and request.user.role not in self.allowed_roles:
            raise PermissionDenied("Это действие недоступно для вашей роли.")

    def data_from(self, serializer_class=None):
        serializer = self.get_serializer(data=self.request.data) if serializer_class is None else (
            serializer_class(data=self.request.data)
        )
        serializer.is_valid(raise_exception=True)
        return serializer.validated_data

    def serialize(self, item, serializer_class=None, many=False):
        if serializer_class is None:
            return self.get_serializer(item, many=many).data
        return serializer_class(item, many=many, context=self.get_serializer_context()).data


class PublicApiView(ApiView):
    permission_classes = [AllowAny]
    authentication_classes = []


class ThrottledPublicApiView(PublicApiView):
    throttle_classes = [ScopedRateThrottle]


class ListApiView(mixins.ListModelMixin, ApiView):
    def get(self, request, *args, **kwargs):
        return self.list(request, *args, **kwargs)
