from datetime import datetime, timedelta, timezone as dt_timezone
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import NatCenterAccession, NatCenterBatch, NatCenterStageEvent as Event


class PersonalMarksTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        cls.member = users.create_user("test_worker")
        cls.staff = users.create_user("test_supervisor", is_staff=True)
        cls.member.groups.add(Group.objects.get_or_create(name="Наццентр")[0])
        cls.staff.groups.add(Group.objects.get_or_create(name="Руководители")[0])
        cls.batch = NatCenterBatch.objects.create(
            intake_code="NC-01", crop="Тест", extracted_on=None, notes="Заметка в карточке",
        )

    def setUp(self):
        self.client.force_login(self.member)
        self.url = reverse("natcenter_personal")

    def mark(self, **fields):
        defaults = {
            "batch": self.batch, "actor": self.member, "stage": Event.Stage.MEASUREMENT,
            "status": Event.Status.DONE, "current": False,
        }
        return Event.objects.create(**{**defaults, **fields})

    def test_only_own_attempts_corrections_and_cancellations_are_returned(self):
        failed = self.mark(status="failed", comment="Попытка")
        correction = self.mark(concentration=Decimal("0.00"), comment="Исправление")
        removed = self.mark(status="pending")
        other = self.mark(actor=self.staff, comment="Чужой комментарий", current=True)
        response = self.client.get(self.url, {"actor": self.staff.pk, "user": self.staff.pk})
        self.assertEqual(response.status_code, 200)
        self.assertIn("no-store", response["Cache-Control"])
        result = response.json()
        self.assertNotIn("Чужой комментарий", str(result))
        self.assertEqual(result["date"], timezone.localdate().isoformat())
        self.assertEqual(result["total"], 3)
        rows = result["rows"]
        self.assertEqual([row["id"] for row in rows], [removed.pk, correction.pk, failed.pk])
        self.assertEqual([row["status"] for row in rows], ["pending", "done", "failed"])
        self.assertEqual(rows[1]["concentration"], "0.00")
        self.assertEqual(rows[1]["comment"], "Исправление")
        self.assertFalse(rows[1]["current"])
        self.assertEqual(rows[1]["code"], "NC-01")
        self.assertEqual(rows[1]["crop"], self.batch.crop)
        self.assertEqual(rows[1]["catalog_number"], "")
        self.assertNotIn("notes", rows[1])
        self.client.force_login(self.staff)
        rows = self.client.get(self.url, {"actor": self.member.pk}).json()["rows"]
        self.assertEqual([row["id"] for row in rows], [other.pk])

    def test_team_work_includes_participants_without_duplicating_author_rows(self):
        colleague = get_user_model().objects.create_user("test_colleague")
        shared = self.mark(actor=self.staff)
        shared.teammates.add(self.member, colleague)
        private = self.mark(actor=self.staff, comment="Чужой результат")
        private.teammates.add(colleague)
        self.mark(actor=self.staff, status="failed")
        mine = self.mark()
        mine.teammates.add(self.staff, colleague)
        result = self.client.get(self.url).json()
        self.assertEqual(result["total"], 2)
        self.assertEqual([row["id"] for row in result["rows"]], [mine.pk, shared.pk])
        self.assertEqual(result["rows"][1]["actor"], self.staff.username)
        self.assertEqual(result["rows"][1]["teammates"], [colleague.username, self.member.username])

    def test_entry_on_behalf_of_a_colleague_visible_in_both_personal_lists(self):
        event = self.mark(actor=self.staff, actor_participated=False, current=True)
        event.teammates.add(self.member)
        for user in (self.staff, self.member):
            with self.subTest(user=user):
                self.client.force_login(user)
                row, = self.client.get(self.url).json()["rows"]
                self.assertEqual(row["actor"], self.staff.username)
                self.assertFalse(row["actor_participated"])
                self.assertEqual(row["teammates"], [self.member.username])

    def test_accession_fields_keep_the_original_catalog_number(self):
        self.batch.accession = NatCenterAccession.objects.create(
            crop="Тест", crop_key="тест", catalog_number="0012", variety="Сорт А", created_by=self.staff,
        )
        self.batch.save(update_fields=["accession"])
        self.mark(current=True)
        row = self.client.get(self.url).json()["rows"][0]
        self.assertEqual(row["catalog_number"], "0012")
        self.assertEqual(row["variety"], "Сорт А")
        self.assertEqual(row["actor"], self.member.username)

    @timezone.override("Asia/Yekaterinburg")
    def test_day_uses_local_midnight_including_only_the_selected_day(self):
        midnight = datetime(2026, 6, 1, 19, tzinfo=dt_timezone.utc)
        for offset in (-1, 0, 86399, 86400):
            event = self.mark(comment=str(offset))
            at = midnight + timedelta(seconds=offset)
            Event.objects.filter(pk=event.pk).update(recorded_at=at, worked_on=timezone.localdate(at))
        result = self.client.get(self.url, {"date": "2026-06-02"}).json()
        self.assertEqual(result["date"], "2026-06-02")
        self.assertEqual(result["timezone"], "Asia/Yekaterinburg")
        self.assertEqual([row["comment"] for row in result["rows"]], ["86399", "0"])
        self.assertEqual(result["rows"][1]["at"], "2026-06-02T00:00:00+05:00")

    def test_pagination_is_stable_and_does_not_query_per_row(self):
        events = [self.mark() for _ in range(26)]
        Event.objects.filter(batch=self.batch).update(recorded_at=timezone.now())
        # Два дополнительных запроса на общие записи и наличие зачтённого дня.
        with self.assertNumQueries(8):
            first = self.client.get(self.url).json()
        second = self.client.get(self.url, {"page": 2}).json()
        self.assertEqual((first["total"], first["pages"], len(first["rows"])), (26, 2, 25))
        self.assertEqual((second["page"], len(second["rows"])), (2, 1))
        self.assertEqual(
            [row["id"] for row in first["rows"] + second["rows"]],
            [event.pk for event in reversed(events)],
        )

    def test_empty_day_invalid_dates_and_method(self):
        self.assertEqual(self.client.get(self.url).json()["rows"], [])
        for raw in ("2026-02-29", "20260601", "2026-W01-1", "не дата"):
            with self.subTest(raw=raw):
                response = self.client.get(self.url, {"date": raw})
                self.assertEqual(response.status_code, 400)
                self.assertIn("error", response.json())
        self.assertEqual(self.client.post(self.url).status_code, 405)
