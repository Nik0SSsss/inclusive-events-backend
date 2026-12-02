from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework.response import Response

from .api_errors import Conflict
from .models import Registration, SupportRequest, User, VolunteerTask
from .schema import responses
from .serializers import CompleteTaskInput, OrganizerTaskSerializer, TaskInput, TaskSerializer, VolunteerSummary
from .services import lock_request
from .views_base import ApiView, ListApiView

ORGANIZER_TAG = ["Организатор"]
VOLUNTEER_TAG = ["Волонтёр"]


def task_details():
    return VolunteerTask.objects.select_related("request__registration__event__venue", "volunteer")


class VolunteersView(ListApiView):
    allowed_roles = (User.Role.ORGANIZER,)
    queryset = User.objects.filter(role=User.Role.VOLUNTEER, is_active=True).order_by("display_name", "pk")
    serializer_class = VolunteerSummary

    @extend_schema(tags=ORGANIZER_TAG, responses=responses(VolunteerSummary(many=True), 401, 403, 404))
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)


class RequestTasksView(ListApiView):
    allowed_roles = (User.Role.ORGANIZER,)
    serializer_class = OrganizerTaskSerializer

    def request_scope(self):
        return SupportRequest.objects.filter(registration__event__organizer=self.request.user)

    def get_queryset(self):
        support = get_object_or_404(self.request_scope(), pk=self.kwargs["request_id"])
        return task_details().filter(request=support)

    @extend_schema(tags=ORGANIZER_TAG, responses=responses(OrganizerTaskSerializer(many=True), 401, 403, 404))
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    @extend_schema(
        tags=ORGANIZER_TAG, request=TaskInput,
        responses=responses(OrganizerTaskSerializer, 400, 401, 403, 404, 409, status=201),
    )
    @transaction.atomic
    def post(self, request, request_id):
        support = lock_request(request_id, self.request_scope())
        if support.status == SupportRequest.Status.REJECTED:
            raise Conflict("request_rejected", "Заявка отклонена.")
        task = VolunteerTask.objects.create(request=support, **self.data_from(TaskInput))
        return Response(self.serialize(task_details().get(pk=task.pk)), status=201)


class OrganizerTaskView(ApiView):
    allowed_roles = (User.Role.ORGANIZER,)
    serializer_class = OrganizerTaskSerializer

    def get_queryset(self):
        return task_details().filter(request__registration__event__organizer=self.request.user)

    @extend_schema(tags=ORGANIZER_TAG, responses=responses(OrganizerTaskSerializer, 401, 403, 404))
    def get(self, request, pk):
        return Response(self.serialize(self.get_object()))


class AssignedTasks(ApiView):
    allowed_roles = (User.Role.VOLUNTEER,)
    serializer_class = TaskSerializer

    def get_queryset(self):
        return task_details().filter(volunteer=self.request.user)


class MyTasksView(ListApiView, AssignedTasks):
    @extend_schema(tags=VOLUNTEER_TAG, responses=responses(TaskSerializer(many=True), 401, 403, 404))
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)


class MyTaskView(AssignedTasks):
    @extend_schema(tags=VOLUNTEER_TAG, responses=responses(TaskSerializer, 401, 403, 404))
    def get(self, request, pk):
        return Response(self.serialize(self.get_object()))


class CompleteTaskView(AssignedTasks):
    @extend_schema(
        tags=VOLUNTEER_TAG, request=CompleteTaskInput, responses=responses(TaskSerializer, 400, 401, 403, 404, 409),
    )
    @transaction.atomic
    def post(self, request, pk):
        candidate = self.get_object()
        registration = Registration.objects.select_for_update().get(pk=candidate.request.registration_id)
        task = self.get_object()
        if task.status == VolunteerTask.Status.COMPLETED:
            return Response(self.serialize(task))
        if registration.status == Registration.Status.CANCELLED or task.status == VolunteerTask.Status.CANCELLED:
            raise Conflict("task_cancelled", "Задача отменена.")
        task.result = self.data_from(CompleteTaskInput)["result"]
        task.status = VolunteerTask.Status.COMPLETED
        task.completed_at = timezone.now()
        task.save(update_fields=["result", "status", "completed_at"])
        return Response(self.serialize(task))
