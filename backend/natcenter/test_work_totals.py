from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.db import connection, connections
from django.test import Client, TestCase, TransactionTestCase, skipUnlessDBFeature
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from users.models import Laboratory, LaboratoryMembership
from .models import NatCenterStageEvent, NatCenterWorkTotal as WorkTotal


class WorkTotalTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        cls.author = users.create_user("author")
        cls.partner = users.create_user("partner")
        cls.staff = users.create_user("staff", is_staff=True)
        cls.lead = users.create_user("supervisor", is_staff=True)
        cls.outside = users.create_user("outside")
        cls.inactive = users.create_user("former", is_staff=True, is_active=False)
        lab = Laboratory.objects.create(name="Тестовая лаборатория")
        for user in (cls.author, cls.partner, cls.staff, cls.lead, cls.outside, cls.inactive):
            LaboratoryMembership.objects.create(user=user, laboratory=lab)
        Group.objects.get_or_create(name="Наццентр")[0].user_set.add(cls.author, cls.partner)
        cls.lead.groups.add(Group.objects.get_or_create(name="Руководители")[0])
        cls.url = reverse("natcenter_totals")

    def setUp(self):
        self.client.force_login(self.author)
        self.today = timezone.localdate()

    def data(self, **fields):
        return {
            "stage": "fixation", "quantity": 12, "worked_on": self.today.isoformat(),
            "request_id": str(uuid4()), **fields,
        }

    def post(self, data, expected=201):
        response = self.client.post(self.url, data, content_type="application/json")
        self.assertEqual(response.status_code, expected, response.content[:500])
        return response.json()

    def get(self, **params):
        response = self.client.get(self.url, params)
        self.assertEqual(response.status_code, 200, response.content[:500])
        return response.json()

    def test_authentication_and_section_access_required(self):
        self.client.logout()
        self.assertEqual(self.client.get(self.url).status_code, 401)
        self.post(self.data(), 401)
        self.client.force_login(self.outside)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.post(self.data(), 403)
        self.assertFalse(WorkTotal.objects.exists())

    def test_author_is_automatic_and_totals_do_not_create_individual_marks(self):
        result = self.post(self.data(comment="  Отчёт ", actor=self.staff.pk))
        record = WorkTotal.objects.get()
        self.assertEqual(result, {"created": True, "id": record.pk, "quantity": 12})
        self.assertEqual(record.actor, self.author)
        response = self.get()
        row = response["rows"][0]
        self.assertEqual(row["comment"], "Отчёт")
        self.assertEqual(row["actor"], "author")
        self.assertEqual(row["participants"], ["author"])
        self.assertEqual(row["worked_on"], self.today.isoformat())
        self.assertTrue(row["at"])
        self.assertTrue(row["can_remove"])
        self.assertFalse(row["removed"])
        counts = {"germination": 0, "fixation": 12, "extraction": 0, "measurement": 0, "done": 12}
        self.assertEqual(response["totals"], counts)
        self.assertEqual(response["teams"], [{"members": ["author"], **counts}])
        self.assertFalse(NatCenterStageEvent.objects.exists())
        self.assertEqual(self.client.get(reverse("natcenter_personal")).json()["total"], 0)

    def test_composition_is_independent_of_order_author_and_number_of_people(self):
        self.post(self.data(quantity=10, team_ids=[self.staff.pk, self.partner.pk]))
        self.client.force_login(self.staff)
        self.post(self.data(stage="germination", quantity=5, team_ids=[self.author.pk, self.partner.pk]))
        self.client.force_login(self.lead)
        self.post(self.data(
            stage="measurement", quantity=9, actor_participated=False,
            team_ids=[self.staff.pk, self.partner.pk, self.author.pk],
        ))
        self.post(self.data(
            quantity=3, actor_participated=False, team_ids=[self.partner.pk, self.staff.pk],
            worked_on=(self.today - timedelta(days=1)).isoformat(),
        ))
        response = self.get()
        self.assertEqual(response["total"], 4)
        self.assertEqual(response["totals"], {
            "germination": 5, "fixation": 13, "extraction": 0, "measurement": 9, "done": 27,
        })
        self.assertEqual(response["teams"], [
            {"members": ["author", "partner", "staff"], "germination": 5, "fixation": 10,
             "extraction": 0, "measurement": 9, "done": 24},
            {"members": ["partner", "staff"], "germination": 0, "fixation": 3,
             "extraction": 0, "measurement": 0, "done": 3},
        ])
        self.assertEqual(self.get(mine="1")["totals"]["done"], 12)
        self.client.force_login(self.author)
        self.assertEqual(self.get()["totals"]["done"], 24)
        self.assertEqual(self.get()["total"], 3)
        self.client.force_login(self.partner)
        self.assertEqual(self.get()["totals"], response["totals"])

    def test_recorded_for_colleagues_is_visible_only_to_author_participant_and_lead(self):
        self.post(self.data(actor_participated=False, team_ids=[self.partner.pk], comment="Для команды"))
        self.assertEqual(self.get()["rows"][0]["participants"], ["partner"])
        self.client.force_login(self.partner)
        row = self.get()["rows"][0]
        self.assertEqual(row["actor"], "author")
        self.assertFalse(row["can_remove"])
        self.client.force_login(self.staff)
        result = self.get(mine="0")
        self.assertEqual(result["total"], 0)
        self.assertEqual(result["totals"]["done"], 0)
        self.assertEqual(result["teams"], [])
        self.client.force_login(self.lead)
        self.assertTrue(self.get()["rows"][0]["can_remove"])
        self.assertEqual(self.get(mine="1")["total"], 0)

    def test_retry_does_not_duplicate_or_accept_another_authors_or_changed_data(self):
        data = self.data(team_ids=[self.partner.pk, self.staff.pk])
        first = self.post(data)
        retry = self.post({**data, "team_ids": list(reversed(data["team_ids"]))}, 200)
        self.assertEqual(retry, {**first, "created": False})
        for difference in [
            {"quantity": 13}, {"comment": "Изменено"}, {"actor_participated": False},
            {"team_ids": [self.partner.pk]}, {"stage": "extraction"},
        ]:
            with self.subTest(difference=difference):
                self.post({**data, **difference}, 409)
        self.client.force_login(self.lead)
        self.post(data, 409)
        self.assertEqual(WorkTotal.objects.count(), 1)
        self.assertEqual(self.get()["totals"]["done"], 12)

    def test_new_request_for_the_same_work_requires_confirmation_and_explanation(self):
        first = self.post(self.data())
        new = self.data(quantity=4)
        warning = self.post(new, 409)
        self.assertEqual(warning["code"], "already_recorded")
        self.assertEqual(warning["conflicts"], [{
            "id": first["id"], "actor": "author", "quantity": 12, "participants": ["author"],
        }])
        self.assertTrue(warning["error"])
        self.assertTrue(warning["token"])
        self.post({**new, "comment": "Дополнительная запись"}, 409)
        self.post({**new, "comment": "  ", "additional_token": warning["token"]}, 409)
        self.assertEqual(WorkTotal.objects.count(), 1)
        self.assertEqual(self.get()["totals"]["done"], 12)
        # Форма может сгенерировать другой UUID после редактирования пояснения.
        confirmed = self.data(quantity=4, comment="Отдельный объём", additional_token=warning["token"])
        saved = self.post(confirmed)
        self.assertTrue(saved["created"])
        self.assertEqual(WorkTotal.objects.get(pk=saved["id"]).comment, "Отдельный объём")
        self.assertFalse(self.post(confirmed, 200)["created"])
        self.assertEqual(self.get()["totals"]["done"], 16)

    def test_colleague_sees_one_conflict_per_record_and_only_overlapping_names(self):
        first = self.post(self.data(
            team_ids=[self.staff.pk, self.partner.pk], comment="Закрытое примечание",
        ))
        self.client.force_login(self.partner)
        result = self.post(self.data(quantity=90), 409)
        self.assertEqual(result["conflicts"], [{
            "id": first["id"], "actor": "author", "quantity": 12, "participants": ["partner"],
        }])
        self.assertNotIn("Закрытое примечание", str(result))
        result = self.post(self.data(team_ids=[self.staff.pk]), 409)
        self.assertEqual(len(result["conflicts"]), 1)
        self.assertEqual(result["conflicts"][0]["participants"], ["partner", "staff"])
        self.assertEqual(WorkTotal.objects.count(), 1)
        self.assertEqual(self.get()["totals"]["done"], 12)

    def test_foreign_participant_is_rejected_before_disclosing_any_conflict(self):
        colleague = get_user_model().objects.create_user("other_lab", is_staff=True)
        other_lab = Laboratory.objects.create(name="Вторая тестовая лаборатория")
        LaboratoryMembership.objects.create(user=colleague, laboratory=other_lab)
        self.client.force_login(colleague)
        self.post(self.data())
        self.client.force_login(self.author)
        response = self.post(self.data(team_ids=[colleague.pk]), 400)
        self.assertNotIn("conflicts", response)
        self.assertNotIn("other_lab", str(response))
        self.assertEqual(WorkTotal.objects.count(), 1)

    def test_recorder_is_not_credited_when_not_included_in_team(self):
        self.post(self.data(actor_participated=False, team_ids=[self.partner.pk]))
        self.post(self.data())
        self.post(self.data(actor_participated=False, team_ids=[self.staff.pk]))
        self.client.force_login(self.lead)
        result = self.post(self.data(
            actor_participated=False, team_ids=[self.partner.pk, self.staff.pk],
        ), 409)
        self.assertEqual([r["participants"] for r in result["conflicts"]], [["partner"], ["staff"]])
        self.assertEqual(self.get()["totals"]["done"], 36)

    def test_token_is_bound_to_sender_team_quantity_and_conflicting_records(self):
        self.post(self.data(team_ids=[self.partner.pk]))
        data = self.data(team_ids=[self.partner.pk])
        token = self.post(data, 409)["token"]
        confirmed = {**data, "comment": "Второй объём", "additional_token": token}
        for change in (
            {"quantity": 20}, {"team_ids": []}, {"actor_participated": False},
            {"additional_token": token + "!"}, {"additional_token": 12},
        ):
            with self.subTest(change=change):
                self.post({**confirmed, **change}, 409)
        self.client.force_login(self.partner)
        self.post({**confirmed, "team_ids": [self.author.pk]}, 409)
        self.client.force_login(self.author)
        self.assertEqual(WorkTotal.objects.count(), 1)
        self.post(confirmed)
        stale = self.post({**confirmed, "request_id": str(uuid4())}, 409)
        self.assertNotEqual(token, stale["token"])
        self.assertEqual(len(stale["conflicts"]), 2)
        self.assertEqual(WorkTotal.objects.count(), 2)

    def test_other_date_stage_or_removed_entry_does_not_block_new_work(self):
        record = self.post(self.data(team_ids=[self.partner.pk]))
        self.client.force_login(self.partner)
        self.post(self.data(worked_on=(self.today - timedelta(days=1)).isoformat()))
        self.post(self.data(stage="measurement"))
        pending = self.data()
        self.post(pending, 409)
        self.client.force_login(self.author)
        self.post({"remove": record["id"]}, 200)
        self.client.force_login(self.partner)
        self.post(pending)
        self.assertEqual(self.get()["totals"]["done"], 36)

    def test_removal_preserves_history_and_never_credits_removed_entries(self):
        data = self.data(team_ids=[self.partner.pk])
        pk = self.post(data)["id"]
        self.client.force_login(self.partner)
        self.post({"remove": pk}, 403)
        self.client.force_login(self.staff)
        self.post({"remove": pk}, 403)
        self.client.force_login(self.lead)
        self.assertEqual(self.get()["totals"]["done"], 12)
        self.assertEqual(self.post({"remove": pk}, 200), {"removed": True, "id": pk})
        removed = WorkTotal.objects.get()
        self.assertEqual(removed.removed_by, self.lead)
        self.assertIsNotNone(removed.removed_at)
        self.client.force_login(self.author)
        self.assertFalse(self.post(data, 200)["created"])
        self.post({"remove": pk}, 200)
        self.assertEqual(WorkTotal.objects.get().removed_by, self.lead)
        result = self.get()
        self.assertEqual(result["total"], 1)
        self.assertTrue(result["rows"][0]["removed"])
        self.assertFalse(result["rows"][0]["can_remove"])
        self.assertEqual(result["teams"], [])
        self.assertEqual(result["totals"]["done"], 0)
        own = self.post(self.data())["id"]
        self.post({"remove": own}, 200)
        self.assertEqual(WorkTotal.objects.get(pk=own).removed_by, self.author)

    def test_validation_is_atomic(self):
        bad_ids = [
            [self.author.pk], [self.partner.pk, self.partner.pk], [self.inactive.pk], [self.outside.pk],
            [True], [-1], [2**63], ["1"], [{}], "1", None,
        ]
        invalid = [
            {"quantity": q} for q in (0, -1, 1_000_001, True, 1.5, "1", None)
        ] + [{"team_ids": ids} for ids in bad_ids] + [
            {"actor_participated": False}, {"actor_participated": 1},
            {"stage": "unknown"}, {"comment": "а" * 501}, {"comment": "x\x00"},
            {"worked_on": (self.today + timedelta(days=1)).isoformat()},
            {"worked_on": "20010203"}, {"worked_on": "2001-02-29"}, {"worked_on": None},
            {"request_id": None}, {"request_id": "invalid"},
            {"request_id": "00000000-0000-1000-8000-000000000000"},
        ]
        for fields in invalid:
            with self.subTest(fields=fields):
                self.post(self.data(**fields), 400)
        for payload in [{"remove": True}, {"remove": 1, "quantity": 5}, {"remove": 0}]:
            self.post(payload, 400)
        self.assertFalse(WorkTotal.objects.exists())
        self.post(self.data(quantity=1))
        self.post(self.data(stage="germination", quantity=1_000_000))
        self.assertEqual(self.get()["totals"]["done"], 1_000_001)

    def test_day_filters_are_inclusive_and_use_the_work_date(self):
        first, second, last = [(self.today - timedelta(days=n)).isoformat() for n in (4, 3, 1)]
        for day, quantity in ((first, 1), (second, 2), (last, 4)):
            self.post(self.data(worked_on=day, quantity=quantity))
        self.assertEqual(self.get(start=second, end=second)["totals"]["done"], 2)
        self.assertEqual(self.get(end=second)["totals"]["done"], 3)
        self.assertEqual(self.get(start=second)["totals"]["done"], 6)
        self.assertEqual(self.get(start=self.today.isoformat())["total"], 0)
        for params in [{"start": last, "end": first}, {"start": "20240101"}, {"end": "2021-02-29"}]:
            with self.subTest(params=params):
                self.assertEqual(self.client.get(self.url, params).status_code, 400)

    def test_pagination_does_not_split_totals_or_query_per_entry(self):
        first_id = self.post(self.data(
            quantity=1, worked_on=(self.today - timedelta(days=25)).isoformat(),
        ))["id"]
        with CaptureQueriesContext(connection) as one:
            self.get()
        for offset in range(25):
            self.post(self.data(
                quantity=1, team_ids=[self.partner.pk],
                worked_on=(self.today - timedelta(days=offset)).isoformat(),
            ))
        with CaptureQueriesContext(connection) as many:
            first = self.get()
        self.assertEqual(len(one), len(many))
        last = self.get(page=2)
        self.assertEqual((last["total"], last["pages"], last["page"]), (26, 2, 2))
        self.assertEqual([r["id"] for r in last["rows"]], [first_id])
        self.assertEqual(first["totals"]["done"], 26)
        self.assertEqual(first["teams"], last["teams"])
        self.assertEqual(first["totals"], last["totals"])


@skipUnlessDBFeature("has_select_for_no_key_update")
class ConcurrentWorkTotalTests(TransactionTestCase):
    def test_overlapping_submissions_are_serialized_even_with_different_authors(self):
        users = [
            get_user_model().objects.create_user(name, is_staff=True) for name in ("first", "second")
        ]
        lab = Laboratory.objects.create(name="Тестовая лаборатория")
        for user in users:
            LaboratoryMembership.objects.create(user=user, laboratory=lab)
        url = reverse("natcenter_totals")
        barrier = Barrier(2)

        def submit(index):
            try:
                client = Client()
                client.force_login(users[index])
                data = {
                    "request_id": str(uuid4()), "stage": "fixation", "quantity": 8,
                    "worked_on": timezone.localdate().isoformat(), "team_ids": [users[1 - index].pk],
                }
                barrier.wait(timeout=10)
                response = client.post(url, data, content_type="application/json")
                return response.status_code, response.json()
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(submit, (0, 1)))
        self.assertCountEqual([status for status, _ in results], [201, 409])
        conflict = next(body for status, body in results if status == 409)
        self.assertEqual(conflict["code"], "already_recorded")
        entry = WorkTotal.objects.get()
        self.assertEqual(conflict["conflicts"][0]["id"], entry.pk)
        self.assertEqual(entry.participants.count(), 2)
