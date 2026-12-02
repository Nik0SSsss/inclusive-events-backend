from django.contrib.auth.base_user import BaseUserManager
from django.contrib.auth.models import AbstractUser
from django.db import models
from django.db.models.functions import Lower


class UserManager(BaseUserManager):
    use_in_migrations = True

    @classmethod
    def normalize_email(cls, email):
        return super().normalize_email(email).strip().lower()

    def create_user(self, email, password=None, **extra_fields):
        if not email:
            raise ValueError("Email is required")
        user = self.model(email=self.normalize_email(email), **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None, **extra_fields):
        extra_fields.update(is_staff=True, is_superuser=True, role=User.Role.ADMIN)
        return self.create_user(email, password, **extra_fields)


class User(AbstractUser):
    class Role(models.TextChoices):
        PARTICIPANT = "participant", "Участник"
        ORGANIZER = "organizer", "Организатор"
        VOLUNTEER = "volunteer", "Волонтёр"
        VENUE_REP = "venue_rep", "Представитель площадки"
        ADMIN = "admin", "Администратор"

    username = None
    email = models.EmailField(unique=True)
    display_name = models.CharField(max_length=100)
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.PARTICIPANT)
    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["display_name"]
    objects = UserManager()

    class Meta:
        constraints = [models.UniqueConstraint(Lower("email"), name="unique_email_case_insensitive")]

    def clean(self):
        super().clean()
        self.email = User.objects.normalize_email(self.email)


class Venue(models.Model):
    representative = models.ForeignKey(
        User, on_delete=models.PROTECT, related_name="venues", limit_choices_to={"role": User.Role.VENUE_REP}
    )
    name = models.CharField(max_length=150)
    address = models.CharField(max_length=250)
    entrances = models.TextField(blank=True, max_length=2000)
    passages = models.TextField(blank=True, max_length=2000)
    elevators = models.TextField(blank=True, max_length=2000)
    stairs = models.TextField(blank=True, max_length=2000)
    restrooms = models.TextField(blank=True, max_length=2000)
    seating = models.TextField(blank=True, max_length=2000)
    plan = models.JSONField(default=dict, blank=True)

    def __str__(self):
        return self.name


class Event(models.Model):
    organizer = models.ForeignKey(User, on_delete=models.PROTECT, related_name="events")
    venue = models.ForeignKey(Venue, on_delete=models.PROTECT, related_name="events")
    title = models.CharField(max_length=180)
    description = models.TextField(max_length=5000)
    starts_at = models.DateTimeField(db_index=True)
    capacity = models.PositiveIntegerField()
    registration_open = models.BooleanField(default=True)

    class Meta:
        ordering = ["starts_at", "pk"]
        constraints = [models.CheckConstraint(condition=models.Q(capacity__gte=1), name="event_capacity_positive")]


class Condition(models.Model):
    code = models.SlugField(max_length=60, unique=True)
    name = models.CharField(max_length=150)
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ["code"]

    def __str__(self):
        return self.name


class Registration(models.Model):
    class Status(models.TextChoices):
        CONFIRMED = "confirmed", "Подтверждена"
        CANCELLED = "cancelled", "Отменена"

    event = models.ForeignKey(Event, on_delete=models.PROTECT, related_name="registrations")
    participant = models.ForeignKey(User, on_delete=models.PROTECT, related_name="registrations")
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.CONFIRMED)
    created_at = models.DateTimeField(auto_now_add=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-pk"]
        indexes = [models.Index(fields=["event", "status"])]
        constraints = [
            models.UniqueConstraint(
                fields=["event", "participant"], condition=models.Q(status="confirmed"),
                name="one_confirmed_registration",
            ),
        ]


class SupportRequest(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Новая"
        IN_REVIEW = "in_review", "На рассмотрении"
        APPROVED = "approved", "Согласована"
        REJECTED = "rejected", "Отклонена"
        CANCELLED = "cancelled", "Отменена"

    registration = models.ForeignKey(Registration, on_delete=models.PROTECT, related_name="requests")
    condition = models.ForeignKey(Condition, on_delete=models.PROTECT)
    comment = models.TextField(blank=True, max_length=1000)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)
    explanation = models.TextField(blank=True, max_length=1000)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-pk"]
        constraints = [
            models.UniqueConstraint(fields=["registration", "condition"], name="one_request_per_condition"),
        ]


class VolunteerTask(models.Model):
    class Status(models.TextChoices):
        ASSIGNED = "assigned", "Назначена"
        COMPLETED = "completed", "Выполнена"
        CANCELLED = "cancelled", "Отменена"

    request = models.ForeignKey(SupportRequest, on_delete=models.PROTECT, related_name="tasks")
    volunteer = models.ForeignKey(User, on_delete=models.PROTECT, related_name="tasks")
    instructions = models.TextField(max_length=1500)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.ASSIGNED)
    result = models.TextField(blank=True, max_length=1000)
    created_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-pk"]
