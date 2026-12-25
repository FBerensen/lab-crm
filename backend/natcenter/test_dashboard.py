from datetime import date
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import NatCenterBatch, NatCenterStageEvent, NatCenterWorkTotal
from .report_models import NatCenterMonthlyReport, NatCenterReportDelivery


class DashboardTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        cls.manager = users.create_user("manager", is_staff=True)
        cls.colleague = users.create_user("colleague", is_staff=True)
        cls.group = Group.objects.get_or_create(name="Руководители")[0]
        cls.group.user_set.add(cls.manager, cls.colleague)
        batch = NatCenterBatch.objects.create(
            intake_code="TEST-001", crop="Тест", registered_by=cls.manager, extracted_on=None,
        )
        today = timezone.localdate()
        event = NatCenterStageEvent.objects.create(
            batch=batch, actor=cls.manager, worked_on=today, stage="germination", status="done",
        )
        event.teammates.add(cls.colleague)
        volume = NatCenterWorkTotal.objects.create(
            actor=cls.manager, request_id=uuid4(), worked_on=today, stage="fixation", quantity=8,
        )
        volume.participants.add(cls.colleague, cls.manager)

    def setUp(self):
        self.url = reverse("natcenter_dashboard")
        self.client.force_login(self.manager)

    def test_summary_matches_individual_reports_without_journal_pages(self):
        with self.assertNumQueries(12):
            response = self.client.get(self.url)
        self.assertIn("no-store", response["Cache-Control"])
        result = response.json()
        self.assertEqual(set(result), {"stats", "work", "progress", "plan"})
        self.assertEqual(result["stats"], self.client.get(reverse("natcenter_stats")).json())
        self.assertEqual(result["plan"], self.client.get(reverse("natcenter_goals")).json())
        work = self.client.get(reverse("natcenter_totals")).json()
        self.assertEqual(result["work"], {key: work[key] for key in ("teams", "totals")})
        progress = self.client.get(reverse("natcenter_stats_samples"), {"filter": "counts"}).json()
        self.assertEqual(result["progress"], {key: progress[key] for key in ("counts", "stages")})

    def test_period_change_skips_annual_plan_and_rejects_bad_dates(self):
        with self.assertNumQueries(9):
            result = self.client.get(self.url, {"plan": "0", "start": "2000-01-01"}).json()
        self.assertNotIn("plan", result)
        self.assertEqual(result["stats"]["totals"]["done"], 1)
        result = self.client.get(self.url, {"plan": "0", "end": "2000-01-01"}).json()
        self.assertEqual(result["progress"]["counts"]["all"], 1)
        self.assertEqual(result["stats"]["totals"]["done"], 0)
        self.assertEqual(result["work"]["totals"]["done"], 0)
        self.assertEqual(self.client.get(self.url, {"start": "2025-02-29"}).status_code, 400)
        self.assertEqual(self.client.post(self.url).status_code, 405)

    def test_session_badge_tracks_only_own_unread_and_checks_role_again(self):
        url = reverse("api_session")
        for month, recipient, read in [
            (1, self.manager, None), (2, self.manager, timezone.now()), (3, self.colleague, None),
        ]:
            report = NatCenterMonthlyReport.objects.create(month=date(2025, month, 1), body="Сводка")
            NatCenterReportDelivery.objects.create(report=report, recipient=recipient, read_at=read)
        self.assertEqual(self.client.get(url).json()["reports_unread"], 1)
        self.manager.groups.remove(self.group)
        self.assertNotIn("reports_unread", self.client.get(url).json())
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.client.logout()
        self.assertEqual(self.client.get(self.url).status_code, 401)
