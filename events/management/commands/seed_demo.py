import os
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from events.demo_plan import make_demo_plan
from events.models import Event, User, Venue


class Command(BaseCommand):
    help = "Создаёт вымышленные аккаунты, площадки и мероприятия для локальной демонстрации."

    @transaction.atomic
    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("Демонстрационные данные доступны только с DJANGO_DEBUG=1.")
        password = os.getenv("DEMO_PASSWORD", "")
        try:
            validate_password(password)
        except ValidationError as exc:
            raise CommandError("Задайте DEMO_PASSWORD. " + " ".join(exc.messages)) from exc

        people = {}
        for alias, role, name in (
            ("participant-a", User.Role.PARTICIPANT, "Участник А"),
            ("participant-b", User.Role.PARTICIPANT, "Участник Б"),
            ("organizer-a", User.Role.ORGANIZER, "Организатор А"),
            ("organizer-b", User.Role.ORGANIZER, "Организатор Б"),
            ("volunteer-a", User.Role.VOLUNTEER, "Волонтёр А"),
            ("volunteer-b", User.Role.VOLUNTEER, "Волонтёр Б"),
            ("venue-rep", User.Role.VENUE_REP, "Представитель площадки"),
        ):
            email = f"{alias}@demo.example"
            user = User.objects.filter(email=email).first()
            if user is None:
                user = User.objects.create_user(email=email, password=password, display_name=name, role=role)
            elif user.role != role or user.is_staff or user.is_superuser:
                raise CommandError(f"Демонстрационный адрес занят другой учётной записью: {email}")
            people[alias] = user

        venues = []
        for name, with_elevator in (("Учебный центр", True), ("Учебный центр, лифт отключён", False)):
            venue, _ = Venue.objects.get_or_create(
                representative=people["venue-rep"], name=name,
                defaults={
                    "address": "Учебная улица, 1", "entrances": "Главный вход без порога.",
                    "passages": "Ширина основных проходов 1,5 м.", "stairs": "Один лестничный пролёт.",
                    "elevators": "Лифт на второй этаж." if with_elevator else "Лифт временно отключён.",
                    "restrooms": "Доступный санузел на первом этаже.",
                    "seating": "Два свободных места у прохода.", "plan": make_demo_plan(with_elevator),
                },
            )
            venues.append(venue)

        for alias, title, venue, capacity in (
            ("organizer-a", "Демонстрационная встреча", venues[0], 25),
            ("organizer-a", "Испытание последнего места", venues[0], 1),
            ("organizer-b", "Встреча другого организатора", venues[1], 15),
        ):
            Event.objects.get_or_create(
                organizer=people[alias], title=title,
                defaults={
                    "venue": venue, "capacity": capacity, "starts_at": timezone.now() + timedelta(days=14),
                    "description": "Событие с вымышленными данными для проверки MVP.",
                },
            )
        self.stdout.write(self.style.SUCCESS("Демонстрационные данные готовы. Пароли существующих аккаунтов сохранены."))
