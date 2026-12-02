from django.db import transaction
from django.db.models import Count, F, Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from .api_errors import Conflict
from .models import Condition, Event, Registration, SupportRequest, VolunteerTask


def events_with_seats():
    return Event.objects.select_related("venue").annotate(
        available_seats=F("capacity") - Count("registrations", filter=Q(registrations__status=Registration.Status.CONFIRMED))
    ).order_by("starts_at", "pk")


def registration_details():
    return Registration.objects.select_related("event", "participant").prefetch_related("requests__condition")


def filled_seats(event):
    return event.registrations.filter(status=Registration.Status.CONFIRMED).count()


@transaction.atomic
def update_event(event_id, organizer, serializer_class, payload):
    event = get_object_or_404(Event.objects.select_for_update(), pk=event_id, organizer=organizer)
    serializer = serializer_class(event, data=payload, partial=True)
    serializer.is_valid(raise_exception=True)
    if serializer.validated_data.get("capacity", event.capacity) < filled_seats(event):
        raise Conflict("capacity_below_confirmed", "Вместимость меньше числа подтверждённых записей.")
    serializer.save()
    return events_with_seats().get(pk=event.pk)


@transaction.atomic
def register(event_id, participant, items):
    event = get_object_or_404(Event.objects.select_for_update(), pk=event_id)
    if not event.registration_open or event.starts_at <= timezone.now():
        raise Conflict("registration_closed", "Запись на мероприятие закрыта.")
    if event.registrations.filter(participant=participant, status=Registration.Status.CONFIRMED).exists():
        raise Conflict("already_registered", "У вас уже есть подтверждённая запись.")
    if filled_seats(event) >= event.capacity:
        raise Conflict("event_full", "Свободных мест нет.")
    ids = [item["condition_id"] for item in items]
    active_ids = set(Condition.objects.select_for_update().filter(
        pk__in=ids, active=True,
    ).order_by("pk").values_list("pk", flat=True))
    if active_ids != set(ids):
        raise ValidationError({"conditions": "Выберите активные условия из справочника."})

    registration = Registration.objects.create(event=event, participant=participant)
    SupportRequest.objects.bulk_create([
        SupportRequest(registration=registration, **item) for item in items
    ])
    return registration_details().get(pk=registration.pk)


@transaction.atomic
def cancel_registration(registration_id, scope):
    candidate = get_object_or_404(scope.only("event_id"), pk=registration_id)
    Event.objects.select_for_update().get(pk=candidate.event_id)
    registration = Registration.objects.select_for_update().get(pk=candidate.pk)
    if registration.status == Registration.Status.CONFIRMED:
        now = timezone.now()
        registration.status = Registration.Status.CANCELLED
        registration.cancelled_at = now
        registration.save(update_fields=["status", "cancelled_at"])
        registration.requests.exclude(status__in=[
            SupportRequest.Status.REJECTED, SupportRequest.Status.CANCELLED,
        ]).update(status=SupportRequest.Status.CANCELLED, updated_at=now)
        VolunteerTask.objects.filter(
            request__registration=registration, status=VolunteerTask.Status.ASSIGNED,
        ).update(status=VolunteerTask.Status.CANCELLED)
    return registration_details().get(pk=registration.pk)


def lock_request(request_id, scope):
    candidate = get_object_or_404(scope.only("registration_id"), pk=request_id)
    # Cancel, decision, edit, assignment and completion all serialize on the registration.
    registration = Registration.objects.select_for_update().get(pk=candidate.registration_id)
    support = SupportRequest.objects.select_related("registration", "condition").get(pk=candidate.pk)
    if registration.status != Registration.Status.CONFIRMED:
        raise Conflict("registration_cancelled", "Запись на мероприятие отменена.")
    return support
