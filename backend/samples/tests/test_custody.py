from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from lab.models import Audit, Project, Sample, StoragePlace
from users.models import Laboratory, LaboratoryMembership

from ..custody import PAGE_SIZE, _save
from ..custody_models import SampleCustody


class CustodyTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        cls.author = users.create_user("manager", is_staff=True)
        cls.author.groups.add(Group.objects.get_or_create(name="Руководители")[0])
        cls.reader = users.create_user("reader", is_staff=True)
        cls.colleague = users.create_user("colleague")
        cls.colleague.groups.add(Group.objects.get_or_create(name="Наццентр")[0])
        cls.stranger = users.create_user("elsewhere", is_staff=True)
        lab = Laboratory.objects.create(name="Рабочая лаборатория")
        other = Laboratory.objects.create(name="Соседняя лаборатория")
        for user in [cls.author, cls.reader, cls.colleague, cls.stranger]:
            LaboratoryMembership.objects.create(user=user, laboratory=other if user == cls.stranger else lab)
        project = Project.objects.create(title="Пример", manager=cls.author, kind="Проект")
        cls.sample = Sample.objects.create(
            series="ZT", number="1", kind="Другое", project=project, location="Старое место",
        )
        cls.first = StoragePlace.objects.create(name="Первый шкаф")
        cls.second = StoragePlace.objects.create(name="Второй шкаф")
        cls.archived = StoragePlace.objects.create(name="Бывшее место", active=False)

    def setUp(self):
        self.url = reverse("sample_custody", args=[self.sample.pk])
        self.client.force_login(self.author)
        self.today = timezone.localdate()

    def get(self, **params):
        response = self.client.get(self.url, params)
        self.assertEqual(response.status_code, 200)
        self.assertIn("no-store", response.headers["Cache-Control"])
        return response.json()

    def post(self, action="move", **params):
        values = {"action": action, "day": self.today.isoformat()}
        if "state" not in params:
            values["state"] = self.get()["state"]
        return self.client.post(self.url, {**values, **params}, content_type="application/json")

    def test_move_issue_and_return_keep_legacy_location_and_history(self):
        initial = self.get()
        self.assertEqual(initial["state"]["location"], "Старое место")
        self.assertEqual({row["id"] for row in initial["people"]}, {self.reader.pk, self.colleague.pk})
        self.assertNotIn(self.archived.pk, [p["id"] for p in initial["places"]])
        self.assertEqual(self.post(destination=self.first.pk).status_code, 201)
        self.assertEqual(self.post(destination=self.first.pk).status_code, 400)
        self.assertEqual(self.post("issue", recipient=self.colleague.pk, comment="Передано").status_code, 201)
        self.sample.refresh_from_db()
        self.assertEqual(self.sample.original_location, "Старое место")
        self.assertIsNone(self.sample.storage_place_id)
        self.assertEqual(self.sample.location, "")
        state = self.get()
        self.assertTrue(state["issued"])
        self.assertEqual(state["holder"], self.colleague.username)
        self.assertNotIn("people", state)
        self.assertEqual(self.post("issue", recipient=self.reader.pk).status_code, 400)
        self.assertEqual(self.post(destination=self.second.pk).status_code, 400)
        self.colleague.is_active = False
        self.colleague.save()
        self.assertEqual(self.post("return", destination=self.second.pk).status_code, 201)
        self.assertEqual(self.post("return", destination=self.first.pk).status_code, 400)
        self.sample.refresh_from_db()
        self.assertEqual(self.sample.storage_place_id, self.second.pk)
        self.assertEqual(self.sample.location, self.second.name)
        self.first.name = "Переименованный шкаф"
        self.first.save()
        rows = self.get()["rows"]
        self.assertEqual([r["action"] for r in rows], ["return", "issue", "move"])
        self.assertEqual(rows[1]["source"], "Первый шкаф")
        self.assertEqual(rows[1]["comment"], "Передано")
        self.assertEqual(rows[0]["recipient"], self.colleague.username)
        self.assertEqual(rows[0]["actor"], self.author.username)
        self.assertEqual(rows[2]["source"], "Старое место")
        self.assertEqual(Audit.objects.filter(entity="lab.Sample", object_id=str(self.sample.pk)).count(), 3)

    def test_access_and_staff_permission(self):
        self.client.logout()
        self.assertEqual(self.client.get(self.url).status_code, 401)
        self.client.force_login(self.colleague)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.client.force_login(self.reader)
        info = self.get()
        self.assertFalse(info["can_edit"])
        self.assertNotIn("places", info)
        self.assertNotIn("people", info)
        self.assertEqual(self.post(destination=self.first.pk).status_code, 403)
        self.reader.user_permissions.add(Permission.objects.get(content_type__app_label="lab", codename="change_sample"))
        self.assertEqual(self.post(destination=self.first.pk).status_code, 201)
        self.assertEqual(self.client.get(reverse("sample_custody", args=[999999])).status_code, 404)

    def test_rejects_bad_dates_ineligible_users_and_inactive_destinations(self):
        self.sample.received_in_lab_date = self.today - timedelta(days=1)
        self.sample.save()
        for fields in [
            {"destination": self.archived.pk}, {"destination": True},
            {"destination": self.first.pk, "actor": self.reader.pk},
            {"destination": self.first.pk, "day": (self.today + timedelta(days=1)).isoformat()},
            {"destination": self.first.pk, "day": (self.today - timedelta(days=2)).isoformat()},
            {"destination": self.first.pk, "comment": "x" * 501},
            {"action": "issue", "recipient": self.stranger.pk},
            {"action": "issue", "recipient": self.author.pk},
            {"action": "issue", "recipient": self.reader.pk, "destination": self.first.pk},
        ]:
            with self.subTest(fields=fields):
                self.assertEqual(self.post(**fields).status_code, 400)
        LaboratoryMembership.objects.filter(user=self.colleague).update(pending=True)
        self.assertEqual(self.post("issue", recipient=self.colleague.pk).status_code, 400)
        self.assertFalse(SampleCustody.objects.exists())

    def test_reject_duplicate_after_return_to_same_place_and_admin_change(self):
        initial = self.get()["state"]
        self.sample.storage_place = self.first
        self.sample.save()
        self.assertEqual(self.post(state=initial, destination=self.second.pk).status_code, 409)
        snapshot = self.get()["state"]
        self.assertEqual(self.post(state=snapshot, destination=self.second.pk).status_code, 201)
        self.assertEqual(self.post(destination=self.first.pk).status_code, 201)
        self.assertEqual(self.post(state=snapshot, destination=self.second.pk).status_code, 409)
        self.assertEqual(SampleCustody.objects.count(), 2)

    def test_audit_failure_rolls_back_location_and_event(self):
        body = {"action": "move", "day": self.today.isoformat(), "state": self.get()["state"], "destination": self.first.pk}
        with patch("samples.custody.record", side_effect=RuntimeError), self.assertRaises(RuntimeError):
            _save(self.author, self.sample.pk, body)
        self.sample.refresh_from_db()
        self.assertEqual(self.sample.location, "Старое место")
        self.assertFalse(SampleCustody.objects.exists())

    def test_return_cannot_predate_checkout(self):
        self.assertEqual(self.post("issue", recipient=self.reader.pk).status_code, 201)
        early = (self.today - timedelta(days=1)).isoformat()
        self.assertEqual(self.post("return", destination=self.first.pk, day=early).status_code, 400)
        self.assertTrue(self.get()["issued"])

    def test_history_cursor_stays_stable_during_new_operations(self):
        SampleCustody.objects.bulk_create([
            SampleCustody(sample=self.sample, actor=self.author, revision=i, action="move", target_name="Шкаф")
            for i in range(1, PAGE_SIZE + 3)
        ])
        first = self.get()
        self.assertEqual(len(first["rows"]), PAGE_SIZE)
        self.assertEqual(self.post(destination=self.second.pk).status_code, 201)
        later = self.get(before=first["before"])
        self.assertEqual([row["revision"] for row in later["rows"]], [2, 1])
        self.assertIsNone(later["before"])
        self.assertEqual(self.client.get(self.url, {"before": "?"}).status_code, 400)
