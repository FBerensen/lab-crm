from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from lab.models import Project, Sample
from .models import NatCenterBatch as Batch, NatCenterStageEvent as Event


DAY = date(2026, 3, 10)


class SampleProgressTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        cls.lead = users.create_user("manager", is_staff=True)
        cls.lead.groups.add(Group.objects.get_or_create(name="Руководители")[0])
        cls.staff = users.create_user("staff", is_staff=True)
        cls.member = users.create_user("operator")
        cls.member.groups.add(Group.objects.get_or_create(name="Наццентр")[0])

    def setUp(self):
        self.client.force_login(self.lead)
        self.url = reverse("natcenter_stats_samples")

    def progress(self, **params):
        response = self.client.get(self.url, params)
        self.assertEqual(response.status_code, 200)
        self.assertIn("no-store", response["Cache-Control"])
        return response.json()

    def batch(self, code, **fields):
        fields.setdefault("extracted_on", None)
        return Batch.objects.create(intake_code=code, crop="Тест", registered_by=self.member, **fields)

    def mark(self, batch, stage, status="done", *, day=DAY, current=True):
        return Event.objects.create(
            batch=batch, actor=self.staff, stage=stage, status=status, worked_on=day, current=current,
        )

    def test_only_leaders_and_admins_have_access(self):
        self.client.logout()
        self.assertEqual(self.client.get(self.url).status_code, 401)
        for user in (self.staff, self.member):
            self.client.force_login(user)
            self.assertEqual(self.client.get(self.url).status_code, 403)
        self.client.force_login(get_user_model().objects.create_superuser("admin"))
        empty = self.progress()
        self.assertEqual((empty["total"], empty["page"], empty["pages"], empty["rows"]), (0, 1, 1, []))
        self.assertFalse(any(empty["counts"].values()))
        self.assertEqual(self.client.post(self.url).status_code, 405)

    def test_rejects_bad_dates_and_unknown_filters(self):
        for params in (
            {"start": "20260203"}, {"end": "2026-02-29"}, {"start": "2026-04-02", "end": "2026-04-01"},
            {"filter": "measurement:unknown"}, {"filter": "unknown:done"}, {"filter": "unfinished"},
        ):
            with self.subTest(params=params):
                response = self.client.get(self.url, params)
                self.assertEqual(response.status_code, 400)
                self.assertIn("error", response.json())

    def test_disjoint_categories_and_all_stage_filters_match_current_rows(self):
        self.batch("untouched")
        self.mark(self.batch("started"), "fixation")
        failed = self.batch("failed")
        self.mark(failed, "fixation")
        self.mark(failed, "measurement", "failed")
        self.mark(failed, "extraction", "failed")
        complete = self.batch("complete")
        for stage in Event.Stage.values:
            self.mark(complete, stage)
        result = self.progress()
        self.assertEqual(result["counts"], {
            "all": 4, "untouched": 1, "started": 1, "complete": 1, "failed": 1, "finished": 1,
        })
        journal = self.client.get(reverse("natcenter_samples")).json()["rows"]
        self.assertEqual(result["rows"], journal)
        for key in ("untouched", "started", "failed", "complete"):
            self.assertEqual([r["code"] for r in self.progress(filter=key)["rows"]], [key])
        for stage in Event.Stage.values:
            for status in Event.Status.values:
                with self.subTest(stage=stage, status=status):
                    expected = [r for r in journal if r["marks"][stage]["status"] == status]
                    self.assertEqual(result["stages"][stage][status], len(expected))
                    page = self.progress(filter=f"{stage}:{status}")
                    self.assertEqual(page["rows"], expected)
                    self.assertEqual(page["total"], len(expected))

    @timezone.override("Asia/Yekaterinburg")
    def test_finished_uses_latest_work_date_and_inclusive_local_bounds(self):
        for offset in (-1, 0, 1):
            batch = self.batch(str(offset))
            for stage in Event.Stage.values:
                day = DAY + timedelta(days=offset if stage == "fixation" else -2)
                self.mark(batch, stage, day=day)
        for params, codes in (
            ({"start": DAY, "end": DAY}, ["0"]), ({"start": DAY}, ["1", "0"]),
            ({"end": DAY}, ["0", "-1"]), ({}, ["1", "0", "-1"]),
        ):
            with self.subTest(params=params):
                data = self.progress(filter="finished", **params)
                self.assertEqual(data["counts"]["complete"], 3)
                self.assertEqual(data["stages"]["fixation"]["done"], 3)
                self.assertEqual(data["counts"]["finished"], len(codes))
                self.assertEqual([row["code"] for row in data["rows"]], codes)
        self.assertEqual(self.progress(start=DAY, end=DAY)["total"], 3)

    def test_superseded_dates_and_failures_are_ignored_and_removal_reopens_card(self):
        batch = self.batch("1")
        self.mark(batch, "fixation", "failed", current=False)
        self.mark(batch, "measurement", day=DAY + timedelta(days=10), current=False)
        for stage in Event.Stage.values:
            self.mark(batch, stage)
        counts = self.progress(end=DAY)["counts"]
        self.assertEqual((counts["finished"], counts["failed"]), (1, 0))
        batch.events.filter(current=True, stage="germination").update(current=False)
        self.mark(batch, "germination", "pending")
        data = self.progress(end=DAY)
        self.assertEqual(data["counts"]["finished"], 0)
        self.assertEqual(data["counts"]["started"], 1)
        self.assertEqual(data["stages"]["germination"]["pending"], 1)

    def test_legacy_zero_measurement_and_extraction_date_are_fallbacks_only(self):
        project = Project.objects.create(title="Учёт", kind="Проект", manager=self.lead)
        sample = Sample.objects.create(series="NC", number="1", kind="Другое", project=project)
        batch = self.batch("", sample=sample, extracted_by=self.staff, extracted_on=DAY, concentration_ng_ul=0)
        self.mark(batch, "germination", day=DAY - timedelta(days=2))
        self.mark(batch, "fixation", day=DAY - timedelta(days=1))
        row, = self.progress(filter="finished", start=DAY, end=DAY)["rows"]
        self.assertEqual(row["code"], sample.code)
        self.assertTrue(row["marks"]["measurement"]["legacy"])
        self.assertEqual(self.progress(end=DAY - timedelta(days=1))["counts"]["finished"], 0)
        self.mark(batch, "extraction", day=DAY - timedelta(days=2))
        self.assertEqual(self.progress(end=DAY - timedelta(days=1))["counts"]["finished"], 1)
        self.mark(batch, "measurement", "pending")
        data = self.progress(filter="measurement:pending")
        self.assertEqual((data["total"], data["counts"]["complete"]), (1, 0))

    def test_pagination_prefetches_current_events_and_teammates_only_for_one_page(self):
        for index in range(13):
            self.mark(self.batch(str(index)), "extraction").teammates.add(self.lead, self.member)
        self.batch("untouched")
        # Сессия, пользователь, роль, сводка, страница, события, коллеги.
        with self.assertNumQueries(7):
            first = self.progress(filter="started")
        self.assertEqual((first["total"], first["page"], first["pages"]), (13, 1, 2))
        self.assertEqual([r["code"] for r in first["rows"]], [str(i) for i in range(12, 0, -1)])
        self.assertEqual(first["rows"][0]["marks"]["extraction"]["teammates"], ["manager", "operator"])
        last = self.progress(filter="started", page=2)
        self.assertEqual([r["code"] for r in last["rows"]], ["0"])
        with self.assertNumQueries(4):
            counts = self.progress(filter="counts")
        self.assertEqual(counts["rows"], [])
        self.assertEqual(counts["total"], 14)
        self.assertEqual(counts["counts"], first["counts"])
