from collections.abc import Mapping

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.utils import timezone
from rest_framework import serializers

from .models import Condition, Event, Registration, SupportRequest, User, Venue, VolunteerTask


class StrictSerializerMixin:
    def to_internal_value(self, data):
        if isinstance(data, Mapping):
            writable = {name for name, field in self.fields.items() if not field.read_only}
            unknown = data.keys() - writable
            if unknown:
                raise serializers.ValidationError({key: ["Неизвестное поле."] for key in sorted(unknown)})
        return super().to_internal_value(data)


class Input(StrictSerializerMixin, serializers.Serializer):
    pass


class EmptyInput(Input):
    pass


class UserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ["id", "email", "display_name", "role"]


class CsrfSerializer(serializers.Serializer):
    csrf_token = serializers.CharField()


class SignedInSerializer(UserSerializer):
    csrf_token = serializers.CharField()

    class Meta(UserSerializer.Meta):
        fields = [*UserSerializer.Meta.fields, "csrf_token"]


class LoginInput(Input):
    email = serializers.EmailField(max_length=254)
    password = serializers.CharField(max_length=128, trim_whitespace=False, write_only=True)


class SignupInput(LoginInput):
    display_name = serializers.CharField(max_length=100)

    def validate(self, attrs):
        candidate = User(email=User.objects.normalize_email(attrs["email"]), display_name=attrs["display_name"])
        try:
            validate_password(attrs["password"], candidate)
        except DjangoValidationError as exc:
            raise serializers.ValidationError({"password": exc.messages}) from exc
        return attrs


class ResetInput(Input):
    email = serializers.EmailField(max_length=254)


class ConfirmResetInput(Input):
    uid = serializers.CharField(max_length=64)
    token = serializers.CharField(max_length=128)
    new_password = serializers.CharField(max_length=128, trim_whitespace=False, write_only=True)


class VenueSummary(serializers.ModelSerializer):
    class Meta:
        model = Venue
        fields = ["id", "name", "address"]


class VenueSerializer(StrictSerializerMixin, serializers.ModelSerializer):
    class Meta:
        model = Venue
        fields = ["id", "name", "address", "entrances", "passages", "elevators", "stairs", "restrooms", "seating"]
        read_only_fields = ["id"]


class EventSerializer(serializers.ModelSerializer):
    venue = VenueSummary()
    available_seats = serializers.IntegerField(min_value=0)
    accepting_registrations = serializers.SerializerMethodField()

    class Meta:
        model = Event
        fields = [
            "id", "title", "description", "starts_at", "venue", "capacity", "available_seats",
            "registration_open", "accepting_registrations",
        ]

    def get_accepting_registrations(self, obj) -> bool:
        return obj.registration_open and obj.starts_at > timezone.now() and obj.available_seats > 0


class EventInput(StrictSerializerMixin, serializers.ModelSerializer):
    venue_id = serializers.PrimaryKeyRelatedField(source="venue", queryset=Venue.objects.all())
    capacity = serializers.IntegerField(min_value=1, max_value=100000)

    class Meta:
        model = Event
        fields = ["title", "description", "starts_at", "venue_id", "capacity", "registration_open"]


class ConditionSerializer(serializers.ModelSerializer):
    class Meta:
        model = Condition
        fields = ["id", "code", "name"]


class ConditionInput(Input):
    condition_id = serializers.IntegerField(min_value=1)
    comment = serializers.CharField(max_length=1000, allow_blank=True, required=False, default="")


class RegistrationInput(Input):
    conditions = ConditionInput(many=True, required=False, default=list, max_length=20)

    def validate_conditions(self, items):
        ids = [item["condition_id"] for item in items]
        if len(set(ids)) != len(ids):
            raise serializers.ValidationError("Каждое условие можно выбрать один раз.")
        if Condition.objects.filter(id__in=ids, active=True).count() != len(ids):
            raise serializers.ValidationError("Выберите активные условия из справочника.")
        return items


class SupportRequestSerializer(serializers.ModelSerializer):
    condition = ConditionSerializer()
    registration_id = serializers.IntegerField()
    event_id = serializers.IntegerField(source="registration.event_id")

    class Meta:
        model = SupportRequest
        fields = [
            "id", "event_id", "registration_id", "condition", "comment", "status", "explanation", "updated_at",
        ]


class RegistrationSerializer(serializers.ModelSerializer):
    event_id = serializers.IntegerField()
    event_title = serializers.CharField(source="event.title")
    requests = SupportRequestSerializer(many=True)

    class Meta:
        model = Registration
        fields = ["id", "event_id", "event_title", "status", "created_at", "cancelled_at", "requests"]


class ParticipantSummary(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ["id", "display_name"]


class OrganizerRegistrationSerializer(RegistrationSerializer):
    participant = ParticipantSummary()

    class Meta(RegistrationSerializer.Meta):
        fields = [*RegistrationSerializer.Meta.fields, "participant"]


class DecisionInput(Input):
    status = serializers.ChoiceField(choices=[
        SupportRequest.Status.PENDING, SupportRequest.Status.IN_REVIEW,
        SupportRequest.Status.APPROVED, SupportRequest.Status.REJECTED,
    ], required=False)
    explanation = serializers.CharField(max_length=1000, allow_blank=True, required=False)

    def validate(self, attrs):
        if not attrs:
            raise serializers.ValidationError("Укажите статус или пояснение.")
        return attrs


class CommentInput(Input):
    comment = serializers.CharField(max_length=1000, allow_blank=True)


class VolunteerSummary(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ["id", "display_name"]


class TaskInput(Input):
    volunteer_id = serializers.PrimaryKeyRelatedField(
        source="volunteer", queryset=User.objects.filter(role=User.Role.VOLUNTEER, is_active=True),
    )
    instructions = serializers.CharField(max_length=1500)


class CompleteTaskInput(Input):
    result = serializers.CharField(max_length=1000, allow_blank=True, required=False, default="")


class TaskSerializer(serializers.ModelSerializer):
    event_id = serializers.IntegerField(source="request.registration.event_id")
    event_title = serializers.CharField(source="request.registration.event.title")
    starts_at = serializers.DateTimeField(source="request.registration.event.starts_at")
    venue = VenueSummary(source="request.registration.event.venue")

    class Meta:
        model = VolunteerTask
        fields = [
            "id", "event_id", "event_title", "starts_at", "venue", "instructions", "status", "result",
            "created_at", "completed_at",
        ]


class OrganizerTaskSerializer(TaskSerializer):
    request_id = serializers.IntegerField()
    volunteer = VolunteerSummary()

    class Meta(TaskSerializer.Meta):
        fields = [*TaskSerializer.Meta.fields, "request_id", "volunteer"]


EDGE_KINDS = {
    "passage": "Проход", "ramp": "Пандус", "elevator": "Лифт", "stairs": "Лестница",
}


class FloorSerializer(Input):
    id = serializers.SlugField(max_length=40)
    label = serializers.CharField(max_length=100)
    width = serializers.IntegerField(min_value=1, max_value=10000)
    height = serializers.IntegerField(min_value=1, max_value=10000)


class MapPointSerializer(Input):
    id = serializers.SlugField(max_length=40)
    label = serializers.CharField(max_length=100)
    floor_id = serializers.SlugField(max_length=40)
    x = serializers.FloatField(min_value=0, max_value=10000)
    y = serializers.FloatField(min_value=0, max_value=10000)


class EdgeSerializer(Input):
    id = serializers.SlugField(max_length=40)
    from_id = serializers.SlugField(max_length=40)
    to_id = serializers.SlugField(max_length=40)
    kind = serializers.ChoiceField(choices=list(EDGE_KINDS.items()))
    distance_m = serializers.IntegerField(min_value=1, max_value=10000)
    step_free = serializers.BooleanField()
    enabled = serializers.BooleanField()
    bidirectional = serializers.BooleanField()


class PlanSerializer(Input):
    floors = FloorSerializer(many=True, max_length=30)
    points = MapPointSerializer(many=True, max_length=500)
    edges = EdgeSerializer(many=True, max_length=2000)

    def validate(self, attrs):
        for name in ("floors", "points", "edges"):
            ids = {item["id"] for item in attrs[name]}
            if len(ids) != len(attrs[name]):
                raise serializers.ValidationError({name: "Идентификаторы должны быть уникальными."})
        floors = {item["id"]: item for item in attrs["floors"]}
        points = {item["id"]: item for item in attrs["points"]}
        for point in points.values():
            floor = floors.get(point["floor_id"])
            if not floor or not (0 <= point["x"] <= floor["width"] and 0 <= point["y"] <= floor["height"]):
                raise serializers.ValidationError({"points": f"Точка {point['id']} должна находиться внутри своего этажа."})
        for edge in attrs["edges"]:
            start, end = edge["from_id"], edge["to_id"]
            if start == end or start not in points or end not in points:
                raise serializers.ValidationError({"edges": f"Переход {edge['id']} должен соединять две разные точки."})
            if edge["kind"] == "stairs" and edge["step_free"]:
                raise serializers.ValidationError({"edges": f"Лестница {edge['id']} не может быть без ступеней."})
        return attrs


class RouteInput(Input):
    from_id = serializers.SlugField(max_length=40)
    to_id = serializers.SlugField(max_length=40)
    step_free = serializers.BooleanField(required=False, default=False)


class RouteStepSerializer(serializers.Serializer):
    edge_id = serializers.CharField()
    from_id = serializers.CharField()
    to_id = serializers.CharField()
    kind = serializers.ChoiceField(choices=list(EDGE_KINDS.items()))
    distance_m = serializers.IntegerField()
    instruction = serializers.CharField()


class RouteSerializer(serializers.Serializer):
    found = serializers.BooleanField()
    distance_m = serializers.IntegerField(allow_null=True)
    points = MapPointSerializer(many=True)
    steps = RouteStepSerializer(many=True)
    description = serializers.CharField()


class HealthSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=["ok"])
