import datetime
from datetime import timedelta
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.test.utils import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase
from rest_framework import status
from event.models import Event, Stage, StageAssignment, Registration, Feedback, Result, EventAttribute, EventAttributeValue

User = get_user_model()

TEST_OVERRIDES = {
    "CACHES": {"default": {"BACKEND": "django.core.cache.backends.dummy.DummyCache"}},
    "REST_FRAMEWORK": {
        "DEFAULT_AUTHENTICATION_CLASSES": (
            "rest_framework_simplejwt.authentication.JWTAuthentication",
        ),
        "DEFAULT_PERMISSION_CLASSES": (
            "rest_framework.permissions.IsAuthenticated",
        ),
        "DEFAULT_THROTTLE_CLASSES": [],
    },
}


def make_user(phone, role="participant"):
    return User.objects.create_user(phone=phone, password="StrongPass123", first_name="Test", last_name="User", role=role)


def make_event(organizer, st="draft", capacity=10, title="Test Event"):
    now = timezone.now()
    return Event.objects.create(
        title=title, description="desc", location="Tehran",
        start_time=now + timedelta(days=1), end_time=now + timedelta(days=2),
        capacity=capacity, status=st, organizer=organizer,
    )


def make_stage(event, title="Stage 1"):
    return Stage.objects.create(
        event=event, title=title, description="sdesc",
        start_time=event.start_time + timedelta(hours=1),
        end_time=event.start_time + timedelta(hours=2),
    )


class EventStatusModelTest(TestCase):
    def setUp(self):
        self.org = make_user("09120000101", "organizer")

    def test_create_defaults_to_draft(self):
        e = make_event(self.org)
        self.assertEqual(e.status, Event.Status.DRAFT)

    def test_allowed_draft_to_published(self):
        e = make_event(self.org, st="draft")
        self.assertTrue(e.can_transition_to("published"))
        e.status = "published"
        e.save()
        self.assertEqual(e.status, "published")

    def test_forbidden_draft_to_closed(self):
        e = make_event(self.org, st="draft")
        e.status = "closed"
        with self.assertRaises(ValidationError):
            e.save()

    def test_forbidden_jump_published_to_finished(self):
        e = make_event(self.org, st="published")
        e.status = "finished"
        with self.assertRaises(ValidationError):
            e.save()

    def test_full_chain(self):
        e = make_event(self.org, st="draft")
        for s in ["published", "closed", "finished"]:
            e.status = s
            e.save()
        self.assertEqual(e.status, "finished")
        e.status = "draft"
        with self.assertRaises(ValidationError):
            e.save()

    def test_start_must_be_before_end(self):
        now = timezone.now()
        e = Event(title="x", description="d", location="L", start_time=now + timedelta(days=5), end_time=now + timedelta(days=1), capacity=5, status="draft", organizer=self.org)
        with self.assertRaises(ValidationError):
            e.save()


class EavModelTest(TestCase):
    def setUp(self):
        self.org = make_user("09120000102", "organizer")
        self.event = make_event(self.org, st="published")

    def test_text_value_ok(self):
        a = EventAttribute.objects.create(name="platform", data_type="text")
        v = EventAttributeValue(event=self.event, attribute=a, value_text="zoom")
        v.save()
        self.assertEqual(v.value, "zoom")

    def test_int_value_ok(self):
        a = EventAttribute.objects.create(name="rounds", data_type="int")
        v = EventAttributeValue(event=self.event, attribute=a, value_int=3)
        v.save()
        self.assertEqual(v.value, 3)

    def test_bool_value_ok(self):
        a = EventAttribute.objects.create(name="has_record", data_type="bool")
        v = EventAttributeValue(event=self.event, attribute=a, value_bool=True)
        v.save()
        self.assertTrue(v.value)

    def test_date_value_ok(self):
        a = EventAttribute.objects.create(name="final_day", data_type="date")
        v = EventAttributeValue(event=self.event, attribute=a, value_date=datetime.date(2026, 12, 10))
        v.save()
        self.assertEqual(str(v.value), "2026-12-10")

    def test_wrong_column_fails(self):
        a = EventAttribute.objects.create(name="num2", data_type="int")
        v = EventAttributeValue(event=self.event, attribute=a, value_text="bad")
        with self.assertRaises(ValidationError):
            v.save()

    def test_unique_event_attribute(self):
        a = EventAttribute.objects.create(name="uniq1", data_type="text")
        EventAttributeValue.objects.create(event=self.event, attribute=a, value_text="a")
        with self.assertRaises(Exception):
            EventAttributeValue.objects.create(event=self.event, attribute=a, value_text="b")

    def test_attribute_shared_between_events(self):
        a = EventAttribute.objects.create(name="shared", data_type="text")
        e2 = make_event(self.org, st="published", title="E2")
        EventAttributeValue.objects.create(event=self.event, attribute=a, value_text="v1")
        EventAttributeValue.objects.create(event=e2, attribute=a, value_text="v2")
        self.assertEqual(EventAttributeValue.objects.filter(attribute=a).count(), 2)


class StageModelTest(TestCase):
    def setUp(self):
        self.org = make_user("09120000103", "organizer")
        self.event = make_event(self.org, st="published")

    def test_stage_inside_event_ok(self):
        s = make_stage(self.event)
        self.assertEqual(s.event, self.event)

    def test_stage_outside_event_fails(self):
        with self.assertRaises(ValidationError):
            Stage.objects.create(event=self.event, title="bad", start_time=self.event.start_time - timedelta(days=10), end_time=self.event.start_time - timedelta(days=9))

    def test_assignment_roles(self):
        u = make_user("09120000104")
        s = make_stage(self.event)
        a = StageAssignment.objects.create(stage=s, user=u, role="speaker")
        self.assertEqual(a.role, "speaker")


class RegistrationModelTest(TestCase):
    def setUp(self):
        self.org = make_user("09120000105", "organizer")
        self.p1 = make_user("09120000106", "participant")
        self.p2 = make_user("09120000107", "participant")

    def test_only_published_can_register(self):
        e = make_event(self.org, st="draft")
        with self.assertRaises(ValidationError):
            Registration.objects.create(event=e, user=self.p1)

    def test_duplicate_forbidden(self):
        e = make_event(self.org, st="published")
        Registration.objects.create(event=e, user=self.p1)
        with self.assertRaises(Exception):
            Registration.objects.create(event=e, user=self.p1)

    def test_capacity_checked(self):
        e = make_event(self.org, st="published", capacity=1)
        Registration.objects.create(event=e, user=self.p1)
        with self.assertRaises(ValidationError):
            Registration.objects.create(event=e, user=self.p2)

    def test_organizer_cannot_register_own(self):
        e = make_event(self.org, st="published")
        with self.assertRaises(ValidationError):
            Registration.objects.create(event=e, user=self.org)


class FeedbackResultModelTest(TestCase):
    def setUp(self):
        self.org = make_user("09120000108", "organizer")
        self.p = make_user("09120000109", "participant")

    def test_feedback_only_finished(self):
        e = make_event(self.org, st="published")
        Registration.objects.create(event=e, user=self.p)
        with self.assertRaises(ValidationError):
            Feedback.objects.create(event=e, user=self.p, rating=5)

    def test_feedback_only_registered(self):
        e = make_event(self.org, st="finished")
        with self.assertRaises(ValidationError):
            Feedback.objects.create(event=e, user=self.p, rating=5)

    def test_feedback_rating_range(self):
        e = make_event(self.org, st="published")
        Registration.objects.create(event=e, user=self.p)
        e.status = "closed"
        e.save()
        e.status = "finished"
        e.save()
        with self.assertRaises(ValidationError):
            Feedback.objects.create(event=e, user=self.p, rating=9)
    def test_feedback_ok(self):
        e = make_event(self.org, st="published")
        Registration.objects.create(event=e, user=self.p)
        e.status = "closed"
        e.save()
        e.status = "finished"
        e.save()
        f = Feedback.objects.create(event=e, user=self.p, rating=5, comment="great")
        self.assertEqual(f.rating, 5)
    def test_result_only_finished(self):
        e = make_event(self.org, st="published")
        with self.assertRaises(ValidationError):
            Result.objects.create(event=e, title="R", description="D")

    def test_result_ok(self):
        e = make_event(self.org, st="finished")
        r = Result.objects.create(event=e, title="R", description="D")
        self.assertEqual(r.event, e)


@override_settings(**TEST_OVERRIDES)
class PublicApiTest(APITestCase):
    def setUp(self):
        self.org = make_user("09120000201", "organizer")
        self.draft = make_event(self.org, st="draft", title="Draft E")
        self.pub = make_event(self.org, st="published", title="Pub E")
        fin = make_event(self.org, st="finished", title="Fin E")
        self.res = Result.objects.create(event=fin, title="Final", description="done")

    def test_public_list_only_published(self):
        r = self.client.get("/api/events/")
        self.assertEqual(r.status_code, status.HTTP_200_OK)
        titles = [x["title"] for x in r.data["results"]] if isinstance(r.data, dict) and "results" in r.data else [x["title"] for x in r.data]
        self.assertIn("Pub E", titles)
        self.assertNotIn("Draft E", titles)

    def test_public_detail_draft_hidden(self):
        r = self.client.get(f"/api/events/{self.draft.id}/")
        self.assertIn(r.status_code, [status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND])

    def test_public_results_only_finished(self):
        r = self.client.get("/api/results/")
        self.assertEqual(r.status_code, status.HTTP_200_OK)
        items = r.data["results"] if isinstance(r.data, dict) and "results" in r.data else r.data
        self.assertTrue(len(items) >= 1)

    def test_participant_cannot_create_event(self):
        p = make_user("09120000202", "participant")
        self.client.force_authenticate(user=p)
        now = timezone.now()
        r = self.client.post("/api/events/", {"title": "x", "description": "d", "location": "L", "start_time": (now + timedelta(days=1)).isoformat(), "end_time": (now + timedelta(days=2)).isoformat(), "capacity": 10}, format="json")
        self.assertIn(r.status_code, [status.HTTP_403_FORBIDDEN, status.HTTP_401_UNAUTHORIZED])


@override_settings(**TEST_OVERRIDES)
class OrganizerApiTest(APITestCase):
    def setUp(self):
        self.org = make_user("09120000203", "organizer")
        self.other = make_user("09120000204", "organizer")
        self.client.force_authenticate(user=self.org)

    def test_create_event_forces_draft(self):
        now = timezone.now()
        r = self.client.post("/api/events/", {"title": "New", "description": "d", "location": "L", "start_time": (now + timedelta(days=1)).isoformat(), "end_time": (now + timedelta(days=2)).isoformat(), "capacity": 20, "status": "published"}, format="json")
        self.assertEqual(r.status_code, status.HTTP_201_CREATED)
        self.assertEqual(r.data["status"], "draft")

    def test_change_status_ok(self):
        e = make_event(self.org, st="draft")
        r = self.client.post(f"/api/events/{e.id}/change-status/", {"status": "published"}, format="json")
        self.assertEqual(r.status_code, status.HTTP_200_OK)
        e.refresh_from_db()
        self.assertEqual(e.status, "published")

    def test_change_status_bad_transition(self):
        e = make_event(self.org, st="draft")
        r = self.client.post(f"/api/events/{e.id}/change-status/", {"status": "closed"}, format="json")
        self.assertEqual(r.status_code, status.HTTP_400_BAD_REQUEST)

    def test_non_owner_cannot_edit(self):
        e = make_event(self.org, st="published")
        self.client.force_authenticate(user=self.other)
        r = self.client.patch(f"/api/events/{e.id}/", {"title": "hack"}, format="json")
        self.assertIn(r.status_code, [status.HTTP_400_BAD_REQUEST, status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND])

    def test_create_event_with_attributes_data(self):
        a1 = EventAttribute.objects.create(name="lvl", data_type="text")
        now = timezone.now()
        r = self.client.post("/api/events/", {"title": "WithAttr", "description": "d", "location": "L", "start_time": (now + timedelta(days=1)).isoformat(), "end_time": (now + timedelta(days=2)).isoformat(), "capacity": 10, "attributes_data": [{"attribute": a1.id, "value": "advanced"}]}, format="json")
        self.assertEqual(r.status_code, status.HTTP_201_CREATED)
        e = Event.objects.get(title="WithAttr")
        self.assertEqual(e.attribute_values.count(), 1)
        self.assertEqual(e.attribute_values.first().value, "advanced")

    def test_stage_create_only_owner(self):
        e = make_event(self.org, st="published")
        sdata = {"event": e.id, "title": "S1", "start_time": (e.start_time + timedelta(hours=1)).isoformat(), "end_time": (e.start_time + timedelta(hours=2)).isoformat()}
        r = self.client.post("/api/stages/", sdata, format="json")
        self.assertEqual(r.status_code, status.HTTP_201_CREATED)
        self.client.force_authenticate(user=self.other)
        r2 = self.client.post("/api/stages/", sdata, format="json")
        self.assertIn(r2.status_code, [status.HTTP_400_BAD_REQUEST, status.HTTP_403_FORBIDDEN])

    def test_result_create_only_finished(self):
        e_pub = make_event(self.org, st="published")
        r = self.client.post("/api/results/", {"event": e_pub.id, "title": "R", "description": "D"}, format="json")
        self.assertEqual(r.status_code, status.HTTP_400_BAD_REQUEST)
        e_fin = make_event(self.org, st="finished", title="Fin2")
        r2 = self.client.post("/api/results/", {"event": e_fin.id, "title": "R", "description": "D"}, format="json")
        self.assertEqual(r2.status_code, status.HTTP_201_CREATED)


@override_settings(**TEST_OVERRIDES)
class ParticipantApiTest(APITestCase):
    def setUp(self):
        self.org = make_user("09120000205", "organizer")
        self.p1 = make_user("09120000206", "participant")
        self.p2 = make_user("09120000207", "participant")
        self.event = make_event(self.org, st="published", capacity=1)

    def test_register_ok(self):
        self.client.force_authenticate(user=self.p1)
        r = self.client.post("/api/registrations/", {"event": self.event.id}, format="json")
        self.assertEqual(r.status_code, status.HTTP_201_CREATED)

    def test_register_duplicate_fails(self):
        self.client.force_authenticate(user=self.p1)
        self.client.post("/api/registrations/", {"event": self.event.id}, format="json")
        r = self.client.post("/api/registrations/", {"event": self.event.id}, format="json")
        self.assertEqual(r.status_code, status.HTTP_400_BAD_REQUEST)

    def test_register_capacity_full(self):
        self.client.force_authenticate(user=self.p1)
        self.client.post("/api/registrations/", {"event": self.event.id}, format="json")
        self.client.force_authenticate(user=self.p2)
        r = self.client.post("/api/registrations/", {"event": self.event.id}, format="json")
        self.assertEqual(r.status_code, status.HTTP_400_BAD_REQUEST)

    def test_register_draft_fails(self):
        e = make_event(self.org, st="draft", title="DraftX")
        self.client.force_authenticate(user=self.p1)
        r = self.client.post("/api/registrations/", {"event": e.id}, format="json")
        self.assertEqual(r.status_code, status.HTTP_400_BAD_REQUEST)

    def test_organizer_cannot_register(self):
        self.client.force_authenticate(user=self.org)
        r = self.client.post("/api/registrations/", {"event": self.event.id}, format="json")
        self.assertEqual(r.status_code, status.HTTP_400_BAD_REQUEST)

    def test_my_registrations_only_mine(self):
        self.client.force_authenticate(user=self.p1)
        self.client.post("/api/registrations/", {"event": self.event.id}, format="json")
        r = self.client.get("/api/registrations/")
        self.assertEqual(r.status_code, status.HTTP_200_OK)
        items = r.data["results"] if isinstance(r.data, dict) and "results" in r.data else r.data
        self.assertTrue(all(x["user_phone"] == self.p1.phone for x in items))

    def test_organizer_sees_participants(self):
        self.client.force_authenticate(user=self.p1)
        self.client.post("/api/registrations/", {"event": self.event.id}, format="json")
        self.client.force_authenticate(user=self.org)
        r = self.client.get("/api/registrations/")
        self.assertEqual(r.status_code, status.HTTP_200_OK)

    def test_feedback_flow(self):
        e = make_event(self.org, st="published", title="FbE", capacity=10)
        self.client.force_authenticate(user=self.p1)
        self.client.post("/api/registrations/", {"event": e.id}, format="json")
        r1 = self.client.post("/api/feedbacks/", {"event": e.id, "rating": 5, "comment": "nice"}, format="json")
        self.assertEqual(r1.status_code, status.HTTP_400_BAD_REQUEST)
        e.status = "closed"
        e.save()
        e.status = "finished"
        e.save()
        r2 = self.client.post("/api/feedbacks/", {"event": e.id, "rating": 5, "comment": "nice"}, format="json")
        self.assertEqual(r2.status_code, status.HTTP_201_CREATED)
        r3 = self.client.post("/api/feedbacks/", {"event": e.id, "rating": 4}, format="json")
        self.assertEqual(r3.status_code, status.HTTP_400_BAD_REQUEST)


@override_settings(**TEST_OVERRIDES)
class AttributeApiTest(APITestCase):
    def setUp(self):
        self.org = make_user("09120000208", "organizer")
        self.event = make_event(self.org, st="published")
        self.client.force_authenticate(user=self.org)

    def test_create_attribute_and_value(self):
        r = self.client.post("/api/attributes/", {"name": "plat1", "data_type": "text"}, format="json")
        self.assertEqual(r.status_code, status.HTTP_201_CREATED)
        aid = r.data["id"]
        r2 = self.client.post("/api/attribute-values/", {"event": self.event.id, "attribute": aid, "value": "zoom"}, format="json")
        self.assertEqual(r2.status_code, status.HTTP_201_CREATED)
        self.assertEqual(r2.data["display_value"], "zoom")

    def test_wrong_type_fails(self):
        a = EventAttribute.objects.create(name="numx", data_type="int")
        r = self.client.post("/api/attribute-values/", {"event": self.event.id, "attribute": a.id, "value": "not-int"}, format="json")
        self.assertEqual(r.status_code, status.HTTP_400_BAD_REQUEST)