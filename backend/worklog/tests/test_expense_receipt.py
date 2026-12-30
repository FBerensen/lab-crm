"""Связь бланка со складом не зависит от содержания и формул бланка."""
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from unittest import skipUnless
from unittest.mock import patch

from django.db import connection, connections
from django.test import Client, TestCase, TransactionTestCase

from assays.models import AssaySetup
from lab.models import Lot, Movement, WorkExpenseRequest
from lab.worklog6 import post_expense
from worklog.tests.test_consumables import UsageFixtures


class ReceiptFixtures(UsageFixtures):
    def setUp(self):
        super().setUp()
        self.enterContext(patch("api.views.calculate_vniir_master_mix", return_value={"balance_ok": True, "rows": []}))
        self.export = self.enterContext(patch("assays.records.export_assay_to_author_folder", return_value="demo.xlsx"))
        self.grant(self.executor)
        self.client.force_login(self.executor)
        self.ink = Lot.objects.create(name="Чернила", unit="мл", quantity=Decimal("10"))
        self.add_plan(self.ink, "3.125")

    def selection(self):
        return {"expense": {"worklog": self.work.pk, "revision": self.sheet()["revision"]}}

    def save(self, data):
        return self.client.post("/api/assays/", data, content_type="application/json")

    def history(self):
        return self.client.get("/api/assays/").json()


class ReceiptTests(ReceiptFixtures, TestCase):
    def test_one_click_uses_plan_and_reserve_once(self):
        Movement.objects.create(task=self.task, lot=self.ink, qty=Decimal("0.3"), kind="reserve",
                                actor=self.executor, note="Для печати")
        item, = self.history()["expenses"]
        self.assertEqual(item["id"], self.work.pk)
        body = self.selection()
        response = self.save(body)
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(response.json()["expense"], {"worklog": self.work.pk, "posted": True})
        self.assertEqual(self.balance(self.ink), (Decimal("8.75"), 0))
        self.assertEqual(self.balance(self.labels)[0], 56)
        self.assertEqual(self.history()["expenses"], [])
        self.assertEqual(self.history()["assays"][0]["expense"]["status"], "posted")
        self.assertEqual(self.save(body).status_code, 409)
        self.assertEqual(AssaySetup.objects.count(), 1)
        self.assertEqual(self.export.call_count, 1)
        self.assertEqual(Movement.objects.filter(worklog=self.work).count(), 3)

    def test_use_saved_facts_including_zero_instead_of_plan(self):
        body = self.save_body("0")
        body["items"][1]["free"] = "0,125"
        self.assertEqual(self.send(body).status_code, 200)
        self.assertEqual(self.save(self.selection()).status_code, 201)
        self.assertEqual(self.balance(self.ink)[0], Decimal("9.875"))
        self.assertEqual(self.balance(self.labels)[0], 60)

    def test_only_own_work_and_current_revision_accepted(self):
        self.client.force_login(self.leader)
        self.assertEqual(self.history()["expenses"], [])
        self.assertEqual(self.save(self.selection()).status_code, 403)
        self.client.force_login(self.executor)
        body = self.selection()
        self.line(self.labels, "5")
        self.assertEqual(self.save(body).status_code, 409)
        self.assertFalse(AssaySetup.objects.exists())
        self.assertFalse(Movement.objects.exists())
        self.export.assert_not_called()

    def test_without_post_permission_waits_and_cannot_be_claimed_twice(self):
        self.executor.user_permissions.clear()
        body = self.selection()
        result = self.save(body)
        self.assertEqual(result.status_code, 201)
        self.assertFalse(result.json()["expense"]["posted"])
        self.assertEqual(self.balance(self.ink)[0], 10)
        self.assertEqual(self.history()["assays"][0]["expense"]["status"], "pending")
        self.assertEqual(self.save(self.selection()).status_code, 409)
        self.assertTrue(post_expense(self.work.pk, self.leader))
        self.assertEqual(self.balance(self.ink)[0], Decimal("8.75"))

    def test_no_selection_is_a_regular_save(self):
        result = self.save({})
        self.assertEqual(result.status_code, 201)
        self.assertFalse(WorkExpenseRequest.objects.exists())
        self.assertFalse(Movement.objects.exists())
        self.assertIsNone(self.history()["assays"][0]["expense"])

    def test_failure_to_export_rolls_back_everything(self):
        self.export.side_effect = OSError("test")
        with self.assertLogs("api.views", level="ERROR"):
            self.assertEqual(self.save(self.selection()).status_code, 500)
        self.assertFalse(AssaySetup.objects.exists())
        self.assertFalse(WorkExpenseRequest.objects.exists())
        self.assertFalse(Movement.objects.exists())
        self.assertEqual(self.balance(self.ink)[0], 10)

    def test_partial_shortage_cannot_post_or_export(self):
        self.ink.quantity = Decimal("1.2")
        self.ink.save()
        self.assertEqual(self.save(self.selection()).status_code, 400)
        self.assertFalse(AssaySetup.objects.exists())
        self.assertFalse(WorkExpenseRequest.objects.exists())
        self.assertFalse(Movement.objects.exists())
        self.assertEqual(self.balance(self.labels)[0], 60)
        self.export.assert_not_called()


@skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL row locking")
class ConcurrentReceipts(ReceiptFixtures, TransactionTestCase):
    def test_same_selection_from_two_tabs_creates_one_receipt(self):
        clients = [Client(), Client()]
        for client in clients:
            client.force_login(self.executor)
        body = self.selection()

        def run(client):
            try:
                return client.post("/api/assays/", body, content_type="application/json").status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sorted(pool.map(run, clients)), [201, 409])
        self.assertEqual(AssaySetup.objects.count(), 1)
        self.assertEqual(self.balance(self.ink)[0], Decimal("8.75"))
        self.assertEqual(self.export.call_count, 1)
