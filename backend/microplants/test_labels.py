from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .models import PlantCard


class PlantLabels(TestCase):
    def setUp(self):
        self.staff = get_user_model().objects.create_user("operator", is_staff=True)
        self.card = PlantCard.objects.create(code="М-1", code_key="м-1", crop="Яблоня", date=timezone.localdate(),
                                             quantity=1, created_by=self.staff, owner=self.staff, note="Внутренняя запись")
        self.url = reverse("plant_qr", args=[self.card.token])

    def test_staff_only_and_unknown_uuid(self):
        self.assertEqual(self.client.get(self.url).status_code, 401)
        self.client.force_login(get_user_model().objects.create_user("guest"))
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(reverse("plant_qr", args=[uuid4()])).status_code, 404)
        svg = self.client.get(self.url)
        self.assertEqual(svg.status_code, 200)
        self.assertIn("no-store", svg["Cache-Control"])
        self.assertEqual(svg["Content-Type"], "image/svg+xml")
        self.assertIn(b"<svg", svg.content)
        self.assertNotContains(svg, self.card.note)

    @override_settings(CRM_PUBLIC_URL="https://crm.example.org")
    @patch("microplants.labels.qrcode.QRCode")
    def test_qr_contains_only_stable_frontend_link(self, qr):
        qr.return_value.make_image.return_value.to_string.return_value = b"test"
        self.client.force_login(self.staff)
        self.client.get(self.url)
        qr.return_value.add_data.assert_called_once_with(f"https://crm.example.org/microplants/{self.card.token}")

    @override_settings(CRM_PUBLIC_URL="")
    def test_login_returns_to_same_card(self):
        target = f"/microplants/{self.card.token}"
        self.staff.set_password("test-only-label")
        self.staff.save()
        response = self.client.post(reverse("lab_login"), {
            "next": target, "username": self.staff.username, "password": "test-only-label",
        })
        self.assertRedirects(response, target, fetch_redirect_response=False)
