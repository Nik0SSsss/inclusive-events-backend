from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from django.contrib.auth.hashers import identify_hasher
from django.core import mail
from django.core.cache import cache
from django.db import IntegrityError, close_old_connections, connection
from django.test import Client, TestCase, TransactionTestCase, override_settings, skipUnlessDBFeature
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from events.api_errors import Conflict
from events.demo_plan import make_demo_plan
from events.models import Condition, Event, Registration, SupportRequest, User, Venue
from events.services import register

PASSWORD = "M0onlight-Demo-Account"
NEW_PASSWORD = "D1fferent-Moonlight-Phrase"


class MvpTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        def user(alias, role=User.Role.PARTICIPANT):
            return User.objects.create_user(f"{alias}@example.test", PASSWORD, display_name=alias, role=role)

        cls.participant = user("participant-a")
        cls.other_participant = user("participant-b")
        cls.organizer = user("organizer-a", User.Role.ORGANIZER)
        cls.other_organizer = user("organizer-b", User.Role.ORGANIZER)
        cls.volunteer = user("volunteer-a", User.Role.VOLUNTEER)
        cls.other_volunteer = user("volunteer-b", User.Role.VOLUNTEER)
        cls.venue_rep = user("venue-rep", User.Role.VENUE_REP)
        cls.venue = Venue.objects.create(
            name="Учебный зал", address="Учебная улица, 1", representative=cls.venue_rep, plan=make_demo_plan(),
        )
        cls.event = Event.objects.create(
            organizer=cls.organizer, venue=cls.venue, title="Проверка MVP", description="Тест",
            starts_at=timezone.now() + timedelta(days=3), capacity=1,
        )
        cls.other_event = Event.objects.create(
            organizer=cls.other_organizer, venue=cls.venue, title="Чужое событие", description="Тест",
            starts_at=timezone.now() + timedelta(days=4), capacity=3,
        )
        cls.condition = Condition.objects.get(code="step-free")

    def setUp(self):
        cache.clear()
        self.api = APIClient(enforce_csrf_checks=True)

    def act(self, user=None):
        self.api = APIClient(enforce_csrf_checks=True)
        if user:
            self.api.force_login(user)

    def call(self, method, name, data=None, expected=200, **ids):
        kwargs = {}
        if method not in {"get", "head"}:
            token = self.api.get(reverse("csrf")).json()["csrf_token"]
            kwargs.update(data={} if data is None else data, format="json", HTTP_X_CSRFTOKEN=token)
        response = getattr(self.api, method)(reverse(name, kwargs=ids), **kwargs)
        self.assertEqual(response.status_code, expected, response.content)
        return response.json() if response.content else None

    def make_registration(self, with_condition=True):
        self.act(self.participant)
        data = {"conditions": [{"condition_id": self.condition.pk, "comment": "Встреча у лифта."}]} if with_condition else {}
        return self.call("post", "register", data, 201, event_id=self.event.pk)

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    def test_p01_signup_login_logout_and_reset(self):
        data = {"email": "New@example.test", "password": PASSWORD, "display_name": "Новый участник"}
        denied = self.api.post(reverse("signup"), data, format="json")
        self.assertEqual(denied.status_code, 403)
        self.assertEqual(denied.json()["code"], "csrf_failed")
        self.call("post", "signup", {**data, "role": "organizer"}, 400)
        user = self.call("post", "signup", data, 201)
        self.assertEqual(user["role"], "participant")
        self.assertEqual(user["email"], "new@example.test")
        self.call("post", "signup", {**data, "email": "NEW@example.test"}, 409)
        login_data = {key: data[key] for key in ("email", "password")}
        self.call("post", "login", {**login_data, "password": "wrong"}, 401)

        old_token = self.api.get(reverse("csrf")).json()["csrf_token"]
        signed_in = self.api.post(reverse("login"), login_data, format="json", HTTP_X_CSRFTOKEN=old_token)
        self.assertEqual(signed_in.status_code, 200, signed_in.content)
        self.assertNotEqual(signed_in.json()["csrf_token"], old_token)
        self.assertEqual(self.call("get", "me")["id"], user["id"])
        self.assertEqual(self.api.post(reverse("logout"), {}, format="json", HTTP_X_CSRFTOKEN=old_token).status_code, 403)

        self.call("post", "logout", expected=204)
        self.call("get", "me", expected=401)
        self.call("post", "password-reset", {"email": "unknown@example.test"}, 204)
        self.assertEqual(len(mail.outbox), 0)
        self.call("post", "password-reset", {"email": data["email"]}, 204)
        self.assertEqual(len(mail.outbox), 1)
        link = next(line for line in mail.outbox[0].body.splitlines() if line.startswith("http"))
        parts = urlsplit(link)
        self.assertEqual(parts.path, "/reset-password")
        self.assertFalse(parts.query)
        reset = {key: values[0] for key, values in parse_qs(parts.fragment).items()}
        self.call("post", "password-reset-confirm", {**reset, "new_password": "123"}, 400)
        self.call("post", "password-reset-confirm", {**reset, "new_password": NEW_PASSWORD}, 204)
        self.call("post", "password-reset-confirm", {**reset, "new_password": NEW_PASSWORD}, 400)
        self.call("post", "login", login_data, 401)
        self.call("post", "login", {**login_data, "password": NEW_PASSWORD})

        stored = User.objects.get(pk=user["id"]).password
        self.assertNotEqual(stored, NEW_PASSWORD)
        self.assertEqual(identify_hasher(stored).algorithm, "pbkdf2_sha256")

    def test_p02_scopes_for_registrations_requests_and_tasks(self):
        registration = self.make_registration()
        request_id = registration["requests"][0]["id"]
        self.call("get", "my-registration", pk=registration["id"])
        self.call("get", "my-request", pk=request_id)
        self.act(self.other_participant)
        self.assertEqual(self.call("get", "my-requests")["results"], [])
        self.call("get", "my-registration", expected=404, pk=registration["id"])
        self.call("get", "my-request", expected=404, pk=request_id)
        self.call("patch", "my-request", {"comment": "изменение"}, 404, pk=request_id)
        self.call("post", "cancel", expected=404, pk=registration["id"])

        self.act(self.other_organizer)
        self.assertEqual(self.call("get", "organizer-requests", event_id=self.other_event.pk)["results"], [])
        self.call("get", "organizer-requests", expected=404, event_id=self.event.pk)
        self.call("get", "organizer-registrations", expected=404, event_id=self.event.pk)
        self.call("get", "organizer-registration", expected=404, pk=registration["id"])
        self.call("patch", "organizer-request", {"status": "approved"}, 404, pk=request_id)

        self.act(self.organizer)
        self.call("get", "organizer-request", pk=request_id)
        self.call("get", "organizer-registration", pk=registration["id"])
        task = self.call("post", "request-tasks", {"volunteer_id": self.volunteer.pk, "instructions": "Сопроводить к лифту."},
                         201, request_id=request_id)
        self.act(self.other_volunteer)
        self.assertEqual(self.call("get", "my-tasks")["results"], [])
        self.call("get", "my-task", expected=404, pk=task["id"])
        self.call("post", "complete-task", expected=404, pk=task["id"])
        self.call("get", "my-request", expected=403, pk=request_id)

    def test_p03_catalog_and_organizer_updates(self):
        self.act(self.organizer)
        data = {"title": "Семинар", "description": "Содержание", "venue_id": self.venue.pk,
                "starts_at": (timezone.now() + timedelta(days=6)).isoformat(), "capacity": 3}
        event = self.call("post", "organizer-events", data, 201)
        self.assertEqual(event["available_seats"], 3)
        new_start = timezone.now() + timedelta(days=7)
        event = self.call("patch", "organizer-event", {"capacity": 7, "starts_at": new_start.isoformat()}, pk=event["id"])
        self.assertEqual(event["available_seats"], 7)
        self.act()
        catalog = self.call("get", "catalog")
        self.assertIn(event, catalog["results"])
        self.assertEqual(event, self.call("get", "event-detail", pk=event["id"]))
        self.assertEqual(event["venue"]["id"], self.venue.pk)

    def test_p04_only_one_seat_cancel_and_register_again(self):
        first = self.make_registration(with_condition=False)
        self.assertEqual(first["status"], "confirmed")
        self.assertEqual(self.call("post", "register", expected=409, event_id=self.event.pk)["code"], "already_registered")
        self.act(self.other_participant)
        self.assertEqual(self.call("post", "register", expected=409, event_id=self.event.pk)["code"], "event_full")
        self.act(self.participant)
        cancelled = self.call("post", "cancel", pk=first["id"])
        self.assertEqual(cancelled["status"], "cancelled")
        self.assertEqual(self.call("post", "cancel", pk=first["id"]), cancelled)
        self.assertEqual(self.call("get", "event-detail", pk=self.event.pk)["available_seats"], 1)
        self.act(self.other_participant)
        new = self.call("post", "register", expected=201, event_id=self.event.pk)
        self.assertNotEqual(first["id"], new["id"])
        self.assertEqual(self.call("get", "event-detail", pk=self.event.pk)["available_seats"], 0)

    def test_p05_to_p07_request_decision_and_volunteer_completion(self):
        registration = self.make_registration()
        support = registration["requests"][0]
        self.assertEqual(support["condition"]["code"], "step-free")
        self.assertEqual(support["comment"], "Встреча у лифта.")
        self.assertEqual(support["status"], "pending")
        self.call("patch", "my-request", {"comment": "Встреча у входа."}, pk=support["id"])
        self.act(self.organizer)
        decision = self.call("patch", "organizer-request", {"status": "approved", "explanation": "Лифт доступен."},
                             pk=support["id"])
        task_data = {"volunteer_id": self.volunteer.pk, "instructions": "Встретить у входа."}
        task = self.call("post", "request-tasks", task_data, 201, request_id=support["id"])
        self.act(self.participant)
        self.assertEqual(self.call("get", "my-request", pk=support["id"]), decision)
        self.call("patch", "my-request", {"comment": "Новый комментарий"}, 409, pk=support["id"])
        self.act(self.volunteer)
        personal = self.call("get", "my-task", pk=task["id"])
        self.assertTrue({"comment", "condition", "request_id", "participant", "email"}.isdisjoint(personal))
        self.assertEqual(personal["instructions"], task_data["instructions"])
        result = self.call("post", "complete-task", {"result": "Участник у лифта."}, pk=task["id"])
        self.assertEqual(result["status"], "completed")
        self.act(self.organizer)
        self.assertEqual(self.call("get", "organizer-task", pk=task["id"])["result"], result["result"])

    def test_cancellation_updates_pending_tasks_and_leaves_history(self):
        registration = self.make_registration()
        request_id = registration["requests"][0]["id"]
        self.act(self.organizer)
        task = self.call("post", "request-tasks", {"volunteer_id": self.volunteer.pk, "instructions": "Встретить."},
                         201, request_id=request_id)
        cancelled = self.call("post", "organizer-cancel", pk=registration["id"])
        self.assertEqual(cancelled["requests"][0]["status"], "cancelled")
        self.assertEqual(self.call("get", "organizer-task", pk=task["id"])["status"], "cancelled")
        self.act(self.volunteer)
        self.call("post", "complete-task", expected=409, pk=task["id"])

    def test_p08_passport_and_p09_p10_routes(self):
        self.act(self.venue_rep)
        passport = {
            "name": "Проверка паспорта", "address": "Учебная, 2", "entrances": "Без порога",
            "passages": "Широкие", "elevators": "Есть", "stairs": "Один пролёт",
            "restrooms": "Первый этаж", "seating": "У прохода",
        }
        venue = self.call("post", "managed-venues", passport, 201)
        venue_id = venue["id"]
        self.assertEqual({key: venue[key] for key in passport}, passport)
        self.call("patch", "managed-venue", {"restrooms": "Второй этаж"}, pk=venue_id)
        self.call("put", "replace-plan", make_demo_plan(), pk=venue_id)
        self.act(self.organizer)
        self.assertEqual(self.call("get", "venue-detail", pk=venue_id)["restrooms"], "Второй этаж")
        self.call("put", "replace-plan", make_demo_plan(False), 403, pk=venue_id)
        self.act()
        self.assertEqual(len(self.call("get", "venue-plan", pk=venue_id)["points"]), 6)
        payload = {"from_id": "entrance", "to_id": "hall"}
        short = self.call("post", "route", payload, pk=venue_id)
        self.assertEqual(short["distance_m"], 33)
        self.assertIn("stairs", [step["kind"] for step in short["steps"]])
        accessible = self.call("post", "route", {**payload, "step_free": True}, pk=venue_id)
        self.assertTrue(accessible["found"])
        self.assertEqual(accessible["distance_m"], 53)
        self.assertEqual([x["kind"] for x in accessible["steps"]], ["passage", "elevator", "passage"])
        self.assertEqual([x["id"] for x in accessible["points"]], ["entrance", "lift-bottom", "lift-top", "hall"])
        self.assertEqual(accessible["description"], " ".join(x["instruction"] for x in accessible["steps"]))
        self.call("post", "route", {"from_id": "unknown", "to_id": "hall"}, 400, pk=venue_id)
        self.act(self.venue_rep)
        self.call("put", "replace-plan", make_demo_plan(False), pk=venue_id)
        self.act()
        unavailable = self.call("post", "route", {**payload, "step_free": True}, pk=venue_id)
        self.assertEqual(unavailable, {"found": False, "distance_m": None, "points": [], "steps": [],
                                       "description": "Подходящий маршрут не найден."})

    def test_input_validation_preserves_plan_and_capacity(self):
        self.act(self.venue_rep)
        invalid = make_demo_plan()
        invalid["edges"][1]["step_free"] = True
        self.call("put", "replace-plan", invalid, 400, pk=self.venue.pk)
        self.assertEqual(self.call("get", "venue-plan", pk=self.venue.pk), make_demo_plan())
        self.act(self.organizer)
        self.call("patch", "organizer-event", {"capacity": 2}, pk=self.event.pk)
        self.make_registration(with_condition=False)
        self.act(self.other_participant)
        self.call("post", "register", expected=201, event_id=self.event.pk)
        self.act(self.organizer)
        self.assertEqual(self.call("patch", "organizer-event", {"capacity": 1}, 409, pk=self.event.pk)["code"],
                         "capacity_below_confirmed")
        self.assertEqual(self.call("get", "event-detail", pk=self.event.pk)["capacity"], 2)

    def test_p13_rolls_back_registration_and_linked_request(self):
        self.act(self.participant)
        payload = {"conditions": [{"condition_id": self.condition.pk, "comment": "Встреча у лифта."}]}
        create_requests = SupportRequest.objects.bulk_create

        def fail_after_writing_requests(items):
            create_requests(items)
            raise IntegrityError("Simulated failure inside registration transaction")

        with patch.object(SupportRequest.objects, "bulk_create", side_effect=fail_after_writing_requests):
            error = self.call("post", "register", payload, 503, event_id=self.event.pk)
        self.assertEqual(error["code"], "storage_unavailable")
        self.assertFalse(Registration.objects.filter(event=self.event).exists())
        self.assertFalse(SupportRequest.objects.filter(registration__event=self.event).exists())
        self.assertEqual(self.call("get", "event-detail", pk=self.event.pk)["available_seats"], 1)

    def test_contract_and_documentation_are_public(self):
        self.assertEqual(self.api.get(reverse("api-docs")).status_code, 200)
        schema = self.api.get(reverse("openapi"), HTTP_ACCEPT="application/vnd.oai.openapi+json")
        self.assertEqual(schema.status_code, 200)
        doc = schema.json()
        signup = doc["paths"][reverse("signup")]["post"]
        self.assertEqual(signup["parameters"][0]["name"], "X-CSRFToken")
        self.assertEqual(signup["security"], [{}])
        self.assertEqual(doc["paths"][reverse("me")]["get"]["security"], [{"sessionCookie": []}])

    def test_admin_can_create_staff_role_and_manage_condition_directory(self):
        admin = User.objects.create_superuser("admin@example.test", PASSWORD, display_name="Администратор")
        client = Client()
        client.force_login(admin)
        url = reverse("admin:events_user_add")
        self.assertEqual(client.get(url).status_code, 200)
        response = client.post(url, {
            "email": "new-organizer@example.test", "display_name": "Организатор",
            "role": User.Role.ORGANIZER, "usable_password": "true", "password1": PASSWORD, "password2": PASSWORD,
        })
        self.assertEqual(response.status_code, 302)
        organizer = User.objects.get(email="new-organizer@example.test")
        self.assertEqual(organizer.role, User.Role.ORGANIZER)
        self.assertTrue(organizer.check_password(PASSWORD))
        condition_url = reverse("admin:events_condition_change", args=[self.condition.pk])
        response = client.post(condition_url, {"code": self.condition.code, "name": self.condition.name})
        self.assertEqual(response.status_code, 302)
        self.assertNotIn(self.condition.pk, [item["id"] for item in self.call("get", "conditions")])

    @override_settings(SECURE_SSL_REDIRECT=True, SESSION_COOKIE_SECURE=True, CSRF_COOKIE_SECURE=True)
    def test_p12_https_redirect_and_secure_cookies(self):
        client = Client(enforce_csrf_checks=True)
        redirect = client.get(reverse("health"))
        self.assertEqual(redirect.status_code, 301)
        self.assertTrue(redirect["Location"].startswith("https://"))
        csrf = client.get(reverse("csrf"), secure=True)
        logged_in = client.post(
            reverse("login"), {"email": self.participant.email, "password": PASSWORD},
            content_type="application/json", secure=True, HTTP_ORIGIN="https://testserver",
            HTTP_X_CSRFTOKEN=csrf.json()["csrf_token"],
        )
        self.assertEqual(logged_in.status_code, 200, logged_in.content)
        self.assertTrue(logged_in.cookies["sessionid"]["secure"])
        self.assertTrue(logged_in.cookies["sessionid"]["httponly"])
        self.assertTrue(logged_in.cookies["csrftoken"]["secure"])


class ConcurrencyTests(TransactionTestCase):
    @skipUnlessDBFeature("has_select_for_update")
    def test_p04_parallel_registration_for_last_seat(self):
        organizer = User.objects.create_user("org@example.test", role=User.Role.ORGANIZER)
        rep = User.objects.create_user("rep@example.test", role=User.Role.VENUE_REP)
        venue = Venue.objects.create(name="Зал", address="Улица, 1", representative=rep)
        event = Event.objects.create(
            organizer=organizer, venue=venue, title="Одно место", capacity=1,
            starts_at=timezone.now() + timedelta(days=1),
        )
        participants = [User.objects.create_user(f"person{i}@example.test") for i in range(2)]
        start = Barrier(2)

        def try_to_register(participant):
            close_old_connections()
            try:
                start.wait(timeout=10)
                register(event.pk, participant, [])
                return "confirmed"
            except Conflict as exc:
                return exc.get_codes()
            finally:
                connection.close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(try_to_register, participants))
        self.assertCountEqual(outcomes, ["confirmed", "event_full"])
        self.assertEqual(event.registrations.count(), 1)
