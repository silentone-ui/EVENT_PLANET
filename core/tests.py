from django.contrib.auth import get_user_model
from django.test import TestCase
from django.test.utils import override_settings
from rest_framework.test import APITestCase
from rest_framework import status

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


class RegisterModelTest(TestCase):
    def test_create_user_with_role(self):
        u = User.objects.create_user(
            phone="09120000001", password="StrongPass123",
            first_name="Sara", last_name="Ahmadi", role="participant"
        )
        self.assertEqual(u.role, "participant")
        self.assertTrue(u.check_password("StrongPass123"))

    def test_create_organizer(self):
        u = User.objects.create_user(
            phone="09120000002", password="StrongPass123",
            first_name="Ali", last_name="Rezai", role="organizer"
        )
        self.assertEqual(u.role, "organizer")

    def test_password_required(self):
        with self.assertRaises(Exception):
            User.objects.create_user(
                phone="09120000003", password=None,
                first_name="A", last_name="B"
            )


@override_settings(**TEST_OVERRIDES)
class RegisterApiTest(APITestCase):
    url = "/api/auth/register/"

    def test_register_ok(self):
        data = {
            "phone": "09121234567",
            "first_name": "Sara",
            "last_name": "Ahmadi",
            "password": "StrongPass123",
            "role": "participant",
        }
        r = self.client.post(self.url, data, format="json")
        self.assertEqual(r.status_code, status.HTTP_201_CREATED)
        self.assertTrue(User.objects.filter(phone="09121234567").exists())

    def test_register_default_role_participant(self):
        data = {
            "phone": "09121234568",
            "first_name": "A",
            "last_name": "B",
            "password": "StrongPass123",
        }
        r = self.client.post(self.url, data, format="json")
        self.assertEqual(r.status_code, status.HTTP_201_CREATED)
        u = User.objects.get(phone="09121234568")
        self.assertEqual(u.role, "participant")

    def test_register_bad_phone(self):
        data = {
            "phone": "12345",
            "first_name": "A",
            "last_name": "B",
            "password": "StrongPass123",
        }
        r = self.client.post(self.url, data, format="json")
        self.assertEqual(r.status_code, status.HTTP_400_BAD_REQUEST)

    def test_register_duplicate_phone(self):
        User.objects.create_user(phone="09121234569", password="StrongPass123", first_name="A", last_name="B")
        data = {
            "phone": "09121234569",
            "first_name": "A",
            "last_name": "B",
            "password": "StrongPass123",
        }
        r = self.client.post(self.url, data, format="json")
        self.assertEqual(r.status_code, status.HTTP_400_BAD_REQUEST)


@override_settings(**TEST_OVERRIDES)
class LoginApiTest(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            phone="09129990001", password="StrongPass123",
            first_name="Sara", last_name="Ahmadi", role="organizer"
        )

    def test_login_ok_returns_tokens_and_role(self):
        r = self.client.post("/api/auth/login/", {"phone": "09129990001", "password": "StrongPass123"}, format="json")
        self.assertEqual(r.status_code, status.HTTP_200_OK)
        self.assertIn("access", r.data)
        self.assertIn("refresh", r.data)
        self.assertEqual(r.data["role"], "organizer")
        self.assertEqual(r.data["phone"], "09129990001")

    def test_login_wrong_password(self):
        r = self.client.post("/api/auth/login/", {"phone": "09129990001", "password": "wrong"}, format="json")
        self.assertEqual(r.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_refresh_ok(self):
        login = self.client.post("/api/auth/login/", {"phone": "09129990001", "password": "StrongPass123"}, format="json")
        refresh = login.data["refresh"]
        r = self.client.post("/api/auth/refresh/", {"refresh": refresh}, format="json")
        self.assertEqual(r.status_code, status.HTTP_200_OK)
        self.assertIn("access", r.data)


@override_settings(**TEST_OVERRIDES)
class MeApiTest(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            phone="09129990002", password="StrongPass123",
            first_name="Sara", last_name="Ahmadi", role="participant"
        )

    def test_me_requires_auth(self):
        r = self.client.get("/api/auth/me/")
        self.assertIn(r.status_code, [status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN])

    def test_me_ok(self):
        self.client.force_authenticate(user=self.user)
        r = self.client.get("/api/auth/me/")
        self.assertEqual(r.status_code, status.HTTP_200_OK)
        self.assertEqual(r.data["phone"], "09129990002")
        self.assertEqual(r.data["role"], "participant")