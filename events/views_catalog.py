from django.db import connection
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework.response import Response

from .models import Condition, Event, User, Venue
from .routing import EMPTY_PLAN, find_route
from .schema import responses
from .serializers import (
    ConditionSerializer, EventInput, EventSerializer, HealthSerializer, PlanSerializer, RouteInput,
    RouteSerializer, VenueSerializer,
)
from .services import events_with_seats, update_event
from .views_base import ApiView, ListApiView, PublicApiView


class HealthView(PublicApiView):
    @extend_schema(tags=["Сервис"], responses=responses(HealthSerializer))
    def get(self, request):
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
        return Response({"status": "ok"})


class CatalogView(ListApiView, PublicApiView):
    serializer_class = EventSerializer

    def get_queryset(self):
        return events_with_seats().filter(starts_at__gte=timezone.now())

    @extend_schema(tags=["Мероприятия"], responses=responses(EventSerializer(many=True), 404))
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)


class EventView(PublicApiView):
    serializer_class = EventSerializer

    def get_queryset(self):
        return events_with_seats()

    @extend_schema(tags=["Мероприятия"], responses=responses(EventSerializer, 404))
    def get(self, request, pk):
        return Response(self.serialize(self.get_object()))


class OrganizerEventsView(ListApiView):
    allowed_roles = (User.Role.ORGANIZER,)
    serializer_class = EventSerializer

    def get_queryset(self):
        return events_with_seats().filter(organizer=self.request.user)

    @extend_schema(tags=["Организатор"], responses=responses(EventSerializer(many=True), 401, 403, 404))
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    @extend_schema(
        tags=["Организатор"], request=EventInput, responses=responses(EventSerializer, 400, 401, 403, status=201),
    )
    def post(self, request):
        event = Event.objects.create(organizer=request.user, **self.data_from(EventInput))
        return Response(self.serialize(events_with_seats().get(pk=event.pk)), status=201)


class OrganizerEventView(ApiView):
    allowed_roles = (User.Role.ORGANIZER,)
    serializer_class = EventSerializer

    def get_queryset(self):
        return events_with_seats().filter(organizer=self.request.user)

    @extend_schema(tags=["Организатор"], responses=responses(EventSerializer, 401, 403, 404))
    def get(self, request, pk):
        return Response(self.serialize(self.get_object()))

    @extend_schema(
        tags=["Организатор"], request=EventInput, responses=responses(EventSerializer, 400, 401, 403, 404, 409),
    )
    def patch(self, request, pk):
        event = update_event(pk, request.user, EventInput, request.data)
        return Response(self.serialize(event))


class ConditionListView(ListApiView, PublicApiView):
    queryset = Condition.objects.filter(active=True)
    serializer_class = ConditionSerializer
    pagination_class = None

    @extend_schema(tags=["Справочники"], responses=responses(ConditionSerializer(many=True)))
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)


class VenueView(PublicApiView):
    queryset = Venue.objects.all()
    serializer_class = VenueSerializer

    @extend_schema(tags=["Площадки"], responses=responses(VenueSerializer, 404))
    def get(self, request, pk):
        return Response(self.serialize(self.get_object()))


class VenueListView(ListApiView, PublicApiView):
    queryset = Venue.objects.order_by("name", "pk")
    serializer_class = VenueSerializer

    @extend_schema(tags=["Площадки"], responses=responses(VenueSerializer(many=True), 404))
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)


class ManagedVenuesView(ListApiView):
    allowed_roles = (User.Role.VENUE_REP,)
    serializer_class = VenueSerializer

    def get_queryset(self):
        return Venue.objects.filter(representative=self.request.user).order_by("name", "pk")

    @extend_schema(tags=["Представитель площадки"], responses=responses(VenueSerializer(many=True), 401, 403, 404))
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    @extend_schema(
        tags=["Представитель площадки"], responses=responses(VenueSerializer, 400, 401, 403, status=201),
    )
    def post(self, request):
        venue = Venue.objects.create(representative=request.user, **self.data_from())
        return Response(self.serialize(venue), status=201)


class ManagedVenueView(ApiView):
    allowed_roles = (User.Role.VENUE_REP,)
    serializer_class = VenueSerializer

    def get_queryset(self):
        return Venue.objects.filter(representative=self.request.user)

    @extend_schema(tags=["Представитель площадки"], responses=responses(VenueSerializer, 400, 401, 403, 404))
    def patch(self, request, pk):
        serializer = self.get_serializer(self.get_object(), data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        # Update only submitted columns so a simultaneous plan replacement stays intact.
        self.get_queryset().filter(pk=pk).update(**serializer.validated_data)
        return Response(self.serialize(self.get_object()))


class PlanView(PublicApiView):
    queryset = Venue.objects.all()
    serializer_class = PlanSerializer

    @extend_schema(tags=["Маршруты"], responses=responses(PlanSerializer, 404))
    def get(self, request, pk):
        return Response(self.get_object().plan or EMPTY_PLAN)


class ReplacePlanView(ApiView):
    allowed_roles = (User.Role.VENUE_REP,)
    serializer_class = PlanSerializer

    @extend_schema(tags=["Представитель площадки"], responses=responses(PlanSerializer, 400, 401, 403, 404))
    def put(self, request, pk):
        venue = get_object_or_404(Venue, pk=pk, representative=request.user)
        plan = self.data_from()
        venue.plan = plan
        venue.save(update_fields=["plan"])
        return Response(plan)


class RouteView(PublicApiView):
    queryset = Venue.objects.all()
    serializer_class = RouteInput

    @extend_schema(tags=["Маршруты"], responses=responses(RouteSerializer, 400, 403, 404))
    def post(self, request, pk):
        venue = self.get_object()
        return Response(find_route(venue.plan or EMPTY_PLAN, **self.data_from()))
