from django.db import transaction
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework.response import Response

from .api_errors import Conflict
from .models import Event, Registration, SupportRequest, User
from .schema import responses
from .serializers import (
    CommentInput, DecisionInput, EmptyInput, OrganizerRegistrationSerializer, RegistrationInput,
    RegistrationSerializer, SupportRequestSerializer,
)
from .services import cancel_registration, lock_request, register, registration_details
from .views_base import ApiView, ListApiView

PARTICIPANT_TAG = ["Участник"]
ORGANIZER_TAG = ["Организатор"]


class RegisterView(ApiView):
    allowed_roles = (User.Role.PARTICIPANT,)
    serializer_class = RegistrationInput

    @extend_schema(
        tags=PARTICIPANT_TAG,
        responses=responses(RegistrationSerializer, 400, 401, 403, 404, 409, status=201),
    )
    def post(self, request, event_id):
        registration = register(event_id, request.user, self.data_from()["conditions"])
        return Response(self.serialize(registration, RegistrationSerializer), status=201)


class ParticipantRegistrations(ApiView):
    allowed_roles = (User.Role.PARTICIPANT,)
    serializer_class = RegistrationSerializer

    def get_queryset(self):
        return registration_details().filter(participant=self.request.user)


class MyRegistrationsView(ListApiView, ParticipantRegistrations):
    @extend_schema(tags=PARTICIPANT_TAG, responses=responses(RegistrationSerializer(many=True), 401, 403, 404))
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)


class MyRegistrationView(ParticipantRegistrations):
    @extend_schema(tags=PARTICIPANT_TAG, responses=responses(RegistrationSerializer, 401, 403, 404))
    def get(self, request, pk):
        return Response(self.serialize(self.get_object()))


class CancelRegistrationView(ParticipantRegistrations):
    @extend_schema(tags=PARTICIPANT_TAG, request=None, responses=responses(RegistrationSerializer, 400, 401, 403, 404))
    def post(self, request, pk):
        self.data_from(EmptyInput)
        scope = Registration.objects.filter(participant=request.user)
        return Response(self.serialize(cancel_registration(pk, scope)))


class ParticipantRequests(ApiView):
    allowed_roles = (User.Role.PARTICIPANT,)
    serializer_class = SupportRequestSerializer

    def get_queryset(self):
        return SupportRequest.objects.select_related("registration", "condition").filter(
            registration__participant=self.request.user,
        )


class MyRequestsView(ListApiView, ParticipantRequests):
    @extend_schema(tags=PARTICIPANT_TAG, responses=responses(SupportRequestSerializer(many=True), 401, 403, 404))
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)


class MyRequestView(ParticipantRequests):
    @extend_schema(tags=PARTICIPANT_TAG, responses=responses(SupportRequestSerializer, 401, 403, 404))
    def get(self, request, pk):
        return Response(self.serialize(self.get_object()))

    @extend_schema(
        tags=PARTICIPANT_TAG, request=CommentInput,
        responses=responses(SupportRequestSerializer, 400, 401, 403, 404, 409),
    )
    @transaction.atomic
    def patch(self, request, pk):
        support = lock_request(pk, SupportRequest.objects.filter(registration__participant=request.user))
        if support.status != SupportRequest.Status.PENDING:
            raise Conflict("request_already_reviewed", "Комментарий можно изменить до рассмотрения заявки.")
        support.comment = self.data_from(CommentInput)["comment"]
        support.save(update_fields=["comment", "updated_at"])
        return Response(self.serialize(support))


class OrganizerRegistrationListView(ListApiView):
    allowed_roles = (User.Role.ORGANIZER,)
    serializer_class = OrganizerRegistrationSerializer

    def get_queryset(self):
        event = get_object_or_404(Event, pk=self.kwargs["event_id"], organizer=self.request.user)
        return registration_details().filter(event=event)

    @extend_schema(
        tags=ORGANIZER_TAG, responses=responses(OrganizerRegistrationSerializer(many=True), 401, 403, 404),
    )
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)


class OrganizerRegistrationView(ApiView):
    allowed_roles = (User.Role.ORGANIZER,)
    serializer_class = OrganizerRegistrationSerializer

    @extend_schema(tags=ORGANIZER_TAG, responses=responses(OrganizerRegistrationSerializer, 401, 403, 404))
    def get(self, request, pk):
        registration = get_object_or_404(registration_details(), pk=pk, event__organizer=request.user)
        return Response(self.serialize(registration))


class OrganizerCancelRegistrationView(ApiView):
    allowed_roles = (User.Role.ORGANIZER,)
    serializer_class = OrganizerRegistrationSerializer

    @extend_schema(
        tags=ORGANIZER_TAG, request=None, responses=responses(OrganizerRegistrationSerializer, 400, 401, 403, 404),
    )
    def post(self, request, pk):
        self.data_from(EmptyInput)
        scope = Registration.objects.filter(event__organizer=request.user)
        return Response(self.serialize(cancel_registration(pk, scope)))


class OrganizerRequestsView(ListApiView):
    allowed_roles = (User.Role.ORGANIZER,)
    serializer_class = SupportRequestSerializer

    def get_queryset(self):
        event = get_object_or_404(Event, pk=self.kwargs["event_id"], organizer=self.request.user)
        return SupportRequest.objects.select_related("registration", "condition").filter(registration__event=event)

    @extend_schema(tags=ORGANIZER_TAG, responses=responses(SupportRequestSerializer(many=True), 401, 403, 404))
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)


class OrganizerRequestView(ApiView):
    allowed_roles = (User.Role.ORGANIZER,)
    serializer_class = SupportRequestSerializer

    def get_queryset(self):
        return SupportRequest.objects.select_related("registration", "condition").filter(
            registration__event__organizer=self.request.user,
        )

    @extend_schema(tags=ORGANIZER_TAG, responses=responses(SupportRequestSerializer, 401, 403, 404))
    def get(self, request, pk):
        return Response(self.serialize(self.get_object()))

    @extend_schema(
        tags=ORGANIZER_TAG, request=DecisionInput,
        responses=responses(SupportRequestSerializer, 400, 401, 403, 404, 409),
    )
    @transaction.atomic
    def patch(self, request, pk):
        support = lock_request(pk, SupportRequest.objects.filter(registration__event__organizer=request.user))
        data = self.data_from(DecisionInput)
        for field, value in data.items():
            setattr(support, field, value)
        support.save(update_fields=[*data.keys(), "updated_at"])
        return Response(self.serialize(support))
