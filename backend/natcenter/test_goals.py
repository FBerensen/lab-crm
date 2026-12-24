from datetime import date
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from lab.models import Project, Sample
from .goals import plan_for_year
from .models import (
    NatCenterAccession, NatCenterAnnualGoal as Plan, NatCenterBatch as Batch,
    NatCenterStageEvent as Event, NatCenterWorkTotal,
)


class AnnualGoalTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        cls.manager = users.create_user("manager", is_staff=True)
        cls.manager.groups.add(Group.objects.get_or_create(name="Руководители")[0])
        cls.admin = users.create_superuser("admin", password=None)
        cls.staff = users.create_user("member", is_staff=True)
        cls.member = users.create_user("reader")
        cls.member.groups.add(Group.objects.get_or_create(name="Наццентр")[0])
        cls.url = reverse("natcenter_goals")
        cls.year = timezone.localdate().year
        cls.other = 2004 if cls.year != 2004 else 2008

    def setUp(self):
        self.client.force_login(self.manager)

    def get(self, **params):
        response = self.client.get(self.url, params)
        self.assertEqual(response.status_code, 200, response.content[:500])
        self.assertIn("no-store", response["Cache-Control"])
        return response.json()

    def save(self, expected=200, **values):
        data = {"year": self.year, "target": 12, "revision": 0, "crops": [], **values}
        response = self.client.post(self.url, data, content_type="application/json")
        self.assertEqual(response.status_code, expected, response.content[:500])
        return response.json()

    def batch(self, code, crop="Тест", day=None, sample=None):
        return Batch.objects.create(
            intake_code=code, crop=crop, sample=sample, extracted_on=day,
            extracted_by=self.staff if day else None,
        )

    def mark(self, batch, day, status="done", current=True, stage="extraction"):
        return Event.objects.create(
            batch=batch, actor=self.staff, stage=stage, status=status, current=current, worked_on=day,
        )

    def test_seed_only_for_current_year_and_no_side_effects_on_read(self):
        result = self.get()
        self.assertEqual(result, {
            "year": self.year, "revision": 0, "target": 1000, "done": 0,
            "monthly": [0] * 12, "crops": [], "choices": [], "updated_by": "", "updated_at": None,
        })
        other = self.get(year=self.other)
        self.assertEqual((other["year"], other["target"], other["revision"]), (self.other, 0, 0))
        self.assertEqual(Plan.objects.count(), 1)

    def test_only_superusers_and_leads_can_read_and_edit(self):
        self.client.logout()
        self.assertEqual(self.client.get(self.url).status_code, 401)
        self.save(expected=401)
        for user in (self.staff, self.member):
            self.client.force_login(user)
            self.assertEqual(self.client.get(self.url).status_code, 403)
            self.save(expected=403)
        self.client.force_login(self.admin)
        self.assertEqual(self.get()["target"], 1000)
        self.assertEqual(self.save()["updated_by"], "admin")

    def test_replacement_is_versioned_and_scoped_to_one_year(self):
        current = self.save(crops=[{"crop": " Новая ", "target": 10}])
        self.assertEqual(current["crops"], [{"crop": "Новая", "target": 10, "done": 0}])
        self.assertEqual((current["revision"], current["updated_by"]), (1, "manager"))
        self.assertIsNotNone(current["updated_at"])
        self.assertEqual(current, self.get())
        self.save(expected=409, revision=0, target=50)
        self.assertEqual(current, self.get())
        self.save(expected=409, year=self.other, revision=2)
        self.assertFalse(Plan.objects.filter(year=self.other).exists())
        other = self.save(year=self.other, target=7)
        self.assertEqual((other["target"], other["revision"]), (7, 1))
        self.save(expected=409, year=self.other)
        self.client.force_login(self.admin)
        updated = self.save(revision=current["revision"], target=5, crops=[])
        self.assertEqual((updated["target"], updated["revision"], updated["updated_by"]), (5, 2, "admin"))
        self.assertEqual(updated["crops"], [])
        self.assertEqual(self.get(year=self.other)["target"], 7)
        self.assertEqual(Plan.objects.count(), 2)

    def test_validation_preserves_existing_plan(self):
        before = self.save(crops=[{"crop": "План", "target": 3}])
        invalid = [
            {"year": year} for year in (1999, 2101, True, 2025.0, "2024", None)
        ] + [
            {"target": value} for value in (0, -1, 2**31, True, 1.5, None, "20")
        ] + [
            {"revision": value} for value in (None, -1, "1", True, 2**31)
        ] + [
            {"crops": rows} for rows in (
                {}, ["A"], [{}], [{"crop": " ", "target": 1}], [{"crop": "а" * 121, "target": 1}],
                [{"crop": "A", "target": 0}], [{"crop": "A", "target": True}],
                [{"crop": "A", "target": 10}, {"crop": "Б", "target": 3}],
                [{"crop": "Новый   вид", "target": 1}, {"crop": " новый Вид ", "target": 2}],
            )
        ]
        for data in invalid:
            with self.subTest(data=data):
                self.save(expected=400, **{"revision": 1, **data})
        self.assertEqual(self.get(), before)
        for year in ("", "1999", "2101", "2020-01-01", " 2024", "2e03"):
            self.assertEqual(self.client.get(self.url, {"year": year}).status_code, 400)
        for year in (2000, 2100):
            self.assertEqual(self.get(year=year)["year"], year)

    def test_progress_uses_work_dates_and_counts_only_current_completed_cards(self):
        year = self.other
        first = date(year, 1, 1)
        last = date(year, 12, 31)
        previous = date(year - 1, 12, 31)
        # Текущая отметка заменяет дату карточки, даже если работа перенесена на другой год.
        revised = self.batch("01", " КУЛЬТУРА   А ", day=first)
        self.mark(revised, first, current=False)
        self.mark(revised, last).teammates.add(self.admin, self.manager)
        moved = self.batch("02", "Культура А", day=first)
        self.mark(moved, previous)
        for i, status in enumerate(("failed", "pending"), 3):
            batch = self.batch(str(i), day=first)
            self.mark(batch, first, current=False)
            self.mark(batch, first, status=status)
        self.mark(self.batch("05"), first, stage="measurement")
        self.mark(self.batch("06", "Культура А"), first)
        self.mark(self.batch("07"), last, current=False)
        self.mark(self.batch("08", "Другое", day=date(year, 2, 29)), first, stage="fixation")
        self.batch("09", day=previous)
        NatCenterWorkTotal.objects.create(
            stage="extraction", quantity=999, request_id=uuid4(), actor=self.manager, worked_on=first,
        )
        self.assertEqual(self.get(year=year)["done"], 3)
        result = self.save(year=year, target=2, crops=[{"crop": "Культура А", "target": 2}])
        self.assertEqual(result["done"], 3)
        self.assertEqual(result["monthly"], [1, 1] + [0] * 9 + [1])
        self.assertEqual(result["crops"], [{"crop": "Культура А", "target": 2, "done": 2}])
        self.assertEqual(plan_for_year(year - 1)["done"], 2)

    def test_multiple_old_cards_for_the_same_sample_count_only_once(self):
        project = Project.objects.create(title="Архив", kind="Тест", manager=self.manager)
        sample = Sample.objects.create(series="NC", number="1", kind="Другое", project=project)
        self.batch("", day=date(self.year, 7, 1), sample=sample)
        self.batch("", day=date(self.year, 2, 1), sample=sample)
        result = self.get()
        self.assertEqual(result["done"], 1)
        self.assertEqual(result["monthly"][1], 1)

    def test_choices_combine_catalog_data_and_manual_crops_without_duplicates(self):
        self.batch("A", crop="тест")
        NatCenterAccession.objects.create(
            crop="Архив", crop_key="архив", catalog_number="1", variety="Вариант", created_by=self.manager,
        )
        result = self.save(crops=[{"crop": "Тест", "target": 4}, {"crop": "Будущая", "target": 8}])
        self.assertEqual(result["choices"], ["Архив", "Будущая", "Тест"])
        self.assertEqual(self.get()["crops"], [
            {"crop": "Тест", "target": 4, "done": 0}, {"crop": "Будущая", "target": 8, "done": 0},
        ])
