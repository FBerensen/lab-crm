from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from api.urls import urlpatterns
from assays.models import AssaySetup
from equipment.models import Instrument, InstrumentBooking
from lab.models import SourceBlock


POST_ONLY = {
    "api_assays_calc_ta", "api_assays_calc_mix", "marker_review", "natcenter_import", "natcenter_stage", "natcenter_lookup", "natcenter_verify",
}
READ_WRITE = {
    "api_equipment", "api_assays", "marker_documents", "natcenter_samples", "natcenter_totals",
    "natcenter_goals", "natcenter_notifications",
}
NATCENTER_JOURNAL = {
    "natcenter_samples", "natcenter_stage", "natcenter_import", "natcenter_template", "natcenter_history",
    "natcenter_totals", "natcenter_team", "natcenter_personal", "natcenter_lookup",
}


class ApiTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.other = User.objects.create_user(username="other", is_staff=True)
        cls.employee = User.objects.create_user(username="employee", is_staff=True)
        cls.visitor = User.objects.create_user(username="visitor")
        cls.member = User.objects.create_user(username="natcenter_member")
        cls.member.groups.add(Group.objects.get_or_create(name="Наццентр")[0])
        cls.instrument = Instrument.objects.create(name="Тест", code="DEMO-01")

    def booking(self):
        start = (timezone.localtime() + timedelta(days=2)).replace(second=0, microsecond=0)
        return {
            "instrument_id": self.instrument.pk,
            "user": self.other.pk,
            "start_time": start.strftime("%Y-%m-%dT%H:%M"),
            "end_time": (start + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M"),
            "purpose": "Проверка",
        }

    def test_data_endpoints_deny_access_outside_assigned_roles(self):
        for user, status in ((None, 401), (self.visitor, 403), (self.member, 403)):
            if user:
                self.client.force_login(user)
            self.assertEqual(self.client.get("/api/session/").json()["authenticated"], user == self.member)
            for pattern in urlpatterns:
                if pattern.name == "api_session" or (user == self.member and pattern.name in NATCENTER_JOURNAL):
                    continue
                url = reverse(pattern.name, args=[1] if pattern.name == "marker_download" else None)
                with self.subTest(user=user, url=url):
                    if pattern.name not in POST_ONLY:
                        response = self.client.get(url)
                        self.assertEqual(response.status_code, status)
                        self.assertNotIn("Access-Control-Allow-Origin", response)
                    if pattern.name in POST_ONLY | READ_WRITE:
                        response = self.client.post(url, {}, content_type="application/json")
                        self.assertEqual(response.status_code, status)
        self.assertFalse(InstrumentBooking.objects.exists())
        self.assertFalse(AssaySetup.objects.exists())

    def test_session_and_csrf_protected_booking(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.employee)
        session = client.get("/api/session/")
        self.assertIn("no-store", session["Cache-Control"])
        self.assertTrue(session.json()["authenticated"])
        self.assertEqual(session.json()["username"], self.employee.username)
        self.assertTrue(client.cookies["csrftoken"]["httponly"])
        data = self.booking()
        for url in ("/api/equipment/", "/api/assays/", "/api/assays/calc-ta/", "/api/assays/calc-mix/"):
            response = client.post(url, data, content_type="application/json")
            self.assertEqual(response.status_code, 403)
            self.assertEqual(response.json()["code"], "csrf")
        self.assertFalse(InstrumentBooking.objects.exists())
        headers = {"HTTP_X_CSRFTOKEN": session.json()["csrf_token"]}
        response = client.post("/api/equipment/", data, content_type="application/json", **headers)
        self.assertEqual(response.status_code, 201)
        self.assertEqual(InstrumentBooking.objects.get().user, self.employee)
        response = client.get("/api/equipment/")
        self.assertEqual(response.json()["bookings"][0]["start_time"][:16], data["start_time"])
        response = client.post("/api/equipment/", data, content_type="application/json", **headers)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(InstrumentBooking.objects.count(), 1)

    def test_invalid_requests_do_not_write(self):
        self.client.force_login(self.employee)
        for payload in ("{", "[]", "null", {}, {**self.booking(), "instrument_id": 0},
                        {**self.booking(), "start_time": "bad"}, {**self.booking(), "purpose": " "}):
            with self.subTest(payload=payload):
                response = self.client.post("/api/equipment/", payload, content_type="application/json")
                self.assertEqual(response.status_code, 400)
                self.assertIn("error", response.json())
        self.assertEqual(self.client.post("/api/equipment/", {}).status_code, 415)
        self.assertFalse(InstrumentBooking.objects.exists())

    def test_read_endpoints_for_staff(self):
        self.client.force_login(self.employee)
        for pattern in urlpatterns:
            if pattern.name in POST_ONLY or pattern.name == "marker_download":
                continue
            url = reverse(pattern.name)
            with self.subTest(url=url):
                response = self.client.get(url)
                # История требует идентификатор записи, а шаблон выдаётся файлом.
                expected = {
                    "natcenter_history": 400, "natcenter_stats": 403, "natcenter_stats_person": 403,
                    "natcenter_dashboard": 403,
                    "natcenter_stats_samples": 403, "natcenter_goals": 403, "natcenter_notifications": 403,
                }
                self.assertEqual(response.status_code, expected.get(pattern.name, 200))
                if pattern.name == "natcenter_template":
                    self.assertIn("attachment", response["Content-Disposition"])
                else:
                    self.assertIsInstance(response.json(), dict)
                self.assertIn("no-store", response["Cache-Control"])

    def test_blocks_use_original_author_and_bounded_queries(self):
        self.client.force_login(self.employee)
        SourceBlock.objects.bulk_create([
            SourceBlock(name=f"Блок {i}", created_by=self.employee, updated_by=self.other,
                        default_dna_ul=0, default_water_ul=0)
            for i in range(5)
        ])
        # Сессия, пользователь, группы доступа, реестр, блоки вместе с числом позиций.
        with self.assertNumQueries(5):
            blocks = self.client.get("/api/samples/").json()["blocks"]
        self.assertEqual(len(blocks), 5)
        self.assertEqual(blocks[0]["actor"], self.employee.username)
        self.assertEqual(blocks[0]["wells_count"], 0)
        self.assertEqual(blocks[0]["created_on"], timezone.localdate().isoformat())

    @patch("assays.records.export_assay_to_author_folder", side_effect=OSError("private path"))
    @patch("api.views.calculate_vniir_master_mix", return_value={"balance_ok": True, "rows": []})
    def test_export_failure_rolls_back_record(self, calculate, export):
        self.client.force_login(self.employee)
        with self.assertLogs("api.views", level="ERROR"):
            response = self.client.post("/api/assays/", {}, content_type="application/json")
        self.assertEqual(response.status_code, 500)
        self.assertNotIn("private path", response.json()["error"])
        self.assertFalse(AssaySetup.objects.exists())
