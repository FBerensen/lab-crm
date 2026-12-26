from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from unittest import skipUnless

from django.core.exceptions import ValidationError
from django.db import connection, connections
from django.test import Client, TestCase, TransactionTestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from lab.models import Audit, Lot, Movement, Sample, TaskMaterialPlan, WorkExpenseRequest, WorkLog
from lab.worklog6 import post_expense
from worklog.tests.test_stage_expenses import Fixtures


class UsageFixtures(Fixtures):
    def setUp(self):
        super().setUp()
        self.labels = Lot.objects.create(name="Этикетки", unit="шт", quantity=60)
        self.plan = self.add_plan(self.labels, 10)
        self.extra = [Sample.objects.create(series="QA", number=str(n), project=self.project, kind="Другое")
                      for n in range(2, 6)]
        self.task.samples.add(*self.extra)
        self.task.sample = self.sample
        self.task.save()
        self.work.samples.add(self.extra[0])
        self.client.force_login(self.leader)
        self.url = reverse("work_consumables", args=[self.work.pk])
        self.passport = reverse("passport_expenses", args=[self.sample.pk])

    def add_plan(self, lot, amount, distribution="share"):
        return TaskMaterialPlan.objects.create(
            task=self.task, lot=lot, planned_qty=Decimal(amount), distribution=distribution,
            created_by=self.executor, updated_by=self.executor,
        )

    def sheet(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        return response.json()

    def send(self, body):
        return self.client.post(self.url, body, content_type="application/json")

    def save_body(self, qty="5", reserved="0"):
        data = self.sheet()
        items = [{"id": self.labels.pk, "free": qty, "reserved": reserved}]
        items.extend({"id": r["id"], "free": r["free"], "reserved": r["reserved"]}
                     for r in data["rows"] if r["id"] != self.labels.pk)
        return {"action": "save", "revision": data["revision"], "items": items}

    def post_body(self):
        return {"action": "post", "revision": self.sheet()["revision"]}


class ConsumablesTests(UsageFixtures, TestCase):
    def test_preview_available_without_request_and_does_not_spend(self):
        self.client.force_login(self.executor)
        box = Lot.objects.create(name="Коробки", unit="упак", quantity=5)
        self.add_plan(box, 3, "once")
        self.add_plan(self.lot, 100)
        self.assertTrue(self.client.get(reverse("api_worklog")).json()["worklogs"][0]["expenses"])
        entry, = self.client.get(self.passport).json()["entries"]["rows"]
        self.assertEqual(entry["status"], "draft")
        data = self.sheet()
        self.assertEqual((data["samples"], data["size"]), (2, 5))
        self.assertTrue(data["editable"])
        self.assertFalse(data["approvable"])
        self.assertEqual([r["suggested"] for r in data["rows"]], ["40.0000", "4", "3"])
        self.assertEqual(self.send(self.post_body()).status_code, 403)
        self.assertFalse(WorkExpenseRequest.objects.exists())
        self.assertEqual(self.balance(self.labels)[0], 60)

    def test_save_edit_post_and_snapshot_across_both_passports(self):
        self.assertEqual(self.send(self.save_body()).status_code, 200)
        self.assertEqual(self.sheet()["rows"][0]["suggested"], "4")
        self.assertEqual(self.send(self.save_body("6")).status_code, 200)
        self.assertEqual(self.work.expense_lines.get().qty, 6)
        self.assertEqual(self.balance(self.labels)[0], 60)
        self.assertFalse(Movement.objects.filter(worklog=self.work).exists())
        self.assertEqual(Audit.objects.filter(detail__contains="Сохранение факта без списания").count(), 2)
        self.plan.planned_qty = 25
        self.plan.save()
        row, = self.sheet()["rows"]
        self.assertEqual((row["baseline"], row["suggested"]), ("4", "10"))
        late = self.save_body("2")
        body = self.post_body()
        self.assertTrue(self.send(body).json()["created"])
        self.assertFalse(self.send(body).json()["created"])
        self.assertEqual(self.send(late).status_code, 409)
        self.assertEqual(self.balance(self.labels)[0], 54)
        self.assertEqual(Movement.objects.get(worklog=self.work).qty, 6)
        self.assertEqual(self.sheet()["rows"][0]["baseline"], "4")
        for sample in [self.sample, self.extra[0]]:
            entry, = self.client.get(reverse("passport_expenses", args=[sample.pk])).json()["entries"]["rows"]
            self.assertEqual(entry["status"], "posted")
            self.assertEqual(Decimal(entry["lines"][0]["posted"]), 6)

    def test_rounding_pending_and_spent_are_not_counted_twice(self):
        self.plan.planned_qty = 11
        self.plan.save()
        self.assertEqual(self.sheet()["rows"][0]["suggested"], "5")
        other = WorkLog.objects.create(task=self.task, actor=self.executor, operation="Учёт", detail="Другая запись")
        self.line(self.labels, "9", work=other)
        self.assertEqual(self.sheet()["rows"][0]["suggested"], "2")
        self.assertTrue(post_expense(other.pk, self.leader))
        self.assertEqual(self.sheet()["rows"][0]["suggested"], "2")
        self.send(self.save_body("2"))
        self.assertEqual(self.sheet()["rows"][0]["suggested"], "2")

    def test_zero_skips_only_selected_counts_and_preserves_manual_line(self):
        manual = self.line(qty="1.25")
        self.line(self.labels, "5")
        self.assertEqual(self.send(self.save_body("0")).status_code, 200)
        self.assertEqual(self.work.expense_lines.get(), manual)
        self.assertTrue(self.send(self.post_body()).json()["created"])
        self.assertEqual(self.balance(self.labels)[0], 60)
        self.assertEqual(self.balance()[0], Decimal("8.75"))

    def test_no_consumption_does_not_create_empty_posting(self):
        self.assertEqual(self.send(self.save_body("0")).status_code, 200)
        self.assertFalse(self.sheet()["approvable"])
        self.assertEqual(self.client.get(self.passport).json()["entries"]["rows"][0]["status"], "empty")
        self.assertEqual(self.send(self.post_body()).status_code, 400)
        self.assertEqual(self.send(self.save_body("3")).status_code, 200)
        self.assertEqual(self.work.expense_lines.get().qty, 3)

    def test_reserve_and_free_are_separate_and_another_tasks_stock_is_protected(self):
        Movement.objects.create(task=self.task, lot=self.labels, kind="reserve", qty=3, actor=self.leader, note="Резерв")
        self.assertEqual(Decimal(self.sheet()["rows"][0]["reserved_first"]), 3)
        self.assertEqual(self.send(self.save_body("1", "4")).status_code, 400)
        self.assertEqual(self.send(self.save_body("2", "3")).status_code, 200)
        self.assertEqual(self.balance(self.labels), (60, 3))
        self.assertTrue(self.send(self.post_body()).json()["created"])
        self.assertEqual(self.balance(self.labels), (55, 0))

    def test_shortage_rolls_back_whole_group(self):
        self.line(qty="1")
        self.assertEqual(self.send(self.save_body("65")).status_code, 200)
        self.assertEqual(self.send(self.post_body()).status_code, 400)
        self.assertEqual(self.balance()[0], 10)
        self.assertFalse(Movement.objects.filter(worklog=self.work).exists())
        self.assertEqual(self.send(self.save_body("5")).status_code, 200)
        self.assertTrue(self.send(self.post_body()).json()["created"])

    def test_invalid_facts_and_forged_lines_never_modify_request(self):
        body = self.save_body()
        base = body["items"][0]
        for qty in ("-1", "0.5", "1e2", " ", "NaN", "1234567890123", None, True, 2):
            invalid = [dict(base, free=qty)]
            self.assertEqual(self.send(dict(body, items=invalid)).status_code, 400, qty)
        for items in ([], [base, base], [dict(base, id=self.lot.pk)], [dict(base, suggested=40)], [None]):
            self.assertEqual(self.send(dict(body, items=items)).status_code, 400)
        self.assertFalse(WorkExpenseRequest.objects.exists())

    def test_roles_author_saves_warehouse_approves(self):
        self.client.force_login(self.student)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertFalse(self.client.get(reverse("api_worklog")).json()["worklogs"][0]["expenses"])
        self.client.force_login(self.executor)
        self.assertEqual(self.send(self.save_body()).status_code, 200)
        self.assertEqual(self.send(self.post_body()).status_code, 403)
        self.client.force_login(self.stock)
        self.assertFalse(self.sheet()["editable"])
        self.assertEqual(self.send(self.save_body()).status_code, 403)
        self.assertTrue(self.send(self.post_body()).json()["created"])

    def test_plan_membership_stock_and_pending_changes_require_review(self):
        body = self.save_body()
        self.plan.planned_qty = 30
        self.plan.save()
        self.assertEqual(self.send(body).status_code, 409)
        body = self.save_body()
        self.work.samples.add(self.extra[1])
        self.assertEqual(self.send(body).status_code, 409)
        body = self.save_body()
        self.labels.quantity = 11
        self.labels.save()
        self.assertEqual(self.send(body).status_code, 409)
        self.assertEqual(self.send(self.save_body()).status_code, 200)
        approval = self.post_body()
        self.assertEqual(self.send(self.save_body("3")).status_code, 200)
        self.assertEqual(self.send(approval).status_code, 409)
        self.work.samples.remove(self.extra[1])
        self.assertFalse(self.sheet()["approvable"])
        with self.assertRaises(ValidationError):
            post_expense(self.work.pk, self.leader)
        self.assertEqual(self.send(self.save_body()).status_code, 200)
        self.assertTrue(self.send(self.post_body()).json()["created"])

    def test_no_probes_and_corrections_do_not_repeat_shared_plan(self):
        self.work.samples.clear()
        self.assertIsNone(self.sheet()["rows"][0]["suggested"])
        correction = WorkLog.objects.create(actor=self.executor, task=self.task, operation="Исправление",
                                            detail="Текст", correction_of=self.work)
        correction.samples.add(self.sample)
        self.assertEqual(self.client.get(self.passport).json()["entries"]["total"], 0)

    def test_preview_query_count_independent_of_plan_size(self):
        with CaptureQueriesContext(connection) as initial:
            self.sheet()
        for i in range(12):
            self.add_plan(Lot.objects.create(name=f"Папка {i}", unit="шт", quantity=10), 3)
        with CaptureQueriesContext(connection) as larger:
            self.assertEqual(len(self.sheet()["rows"]), 13)
        self.assertLessEqual(len(larger), len(initial))

    def test_creation_in_admin_keeps_counted_lines_pending_even_for_approver(self):
        self.lot = self.labels
        self.grant(self.executor)
        response = self.client_work(self.executor)
        self.assertEqual(response.status_code, 302)
        entry = WorkLog.objects.get(operation="Client operation")
        self.assertEqual(entry.expense_request.status, "pending")
        self.assertEqual(self.balance(self.labels)[0], 60)


class MeasuredExpenseTests(UsageFixtures, TestCase):
    def setUp(self):
        super().setUp()
        self.plan.active = False
        self.plan.save()
        self.ink = Lot.objects.create(name="Чернила", unit="мл", quantity=Decimal("10"))
        self.ink_plan = self.add_plan(self.ink, "3.125")

    def fact(self, free, reserved="0"):
        return {"action": "save", "revision": self.sheet()["revision"],
                "items": [{"id": self.ink.pk, "free": free, "reserved": reserved}]}

    def test_fractional_plan_appears_even_without_counted_items(self):
        self.client.force_login(self.executor)
        self.assertTrue(self.client.get(reverse("api_worklog")).json()["worklogs"][0]["expenses"])
        entry, = self.client.get(self.passport).json()["entries"]["rows"]
        self.assertEqual(entry["status"], "draft")
        row, = self.sheet()["rows"]
        self.assertFalse(row["counted"])
        self.assertEqual(row["suggested"], "1.2500")
        self.assertEqual(self.send(self.fact("1,275")).status_code, 200)
        self.assertEqual(self.balance(self.ink)[0], 10)
        self.assertEqual(self.send(self.post_body()).status_code, 403)
        self.client.force_login(self.stock)
        body = self.post_body()
        self.assertTrue(self.send(body).json()["created"])
        self.assertFalse(self.send(body).json()["created"])
        self.assertEqual(self.balance(self.ink)[0], Decimal("8.7250"))
        self.assertEqual(self.sheet()["rows"][0]["baseline"], "1.2500")
        self.assertEqual(Movement.objects.get(worklog=self.work).qty, Decimal("1.275"))

    def test_mixed_save_preserves_reserve_and_corrected_values(self):
        self.plan.active = True
        self.plan.save()
        stamp = Lot.objects.create(name="Краска", unit="мкл", quantity=1000)
        toner = Lot.objects.create(name="Тонер", unit="г", quantity=10)
        self.add_plan(stamp, "311.25")
        self.add_plan(toner, "3.125", "once")
        Movement.objects.create(task=self.task, lot=toner, kind="reserve", qty=Decimal("1.2"),
                                actor=self.leader, note="Резерв для печати")
        sheet = self.sheet()
        self.assertEqual([r["suggested"] for r in sheet["rows"]], ["4", "1.2500", "124.5000", "3.1250"])
        self.assertEqual(Decimal(sheet["rows"][-1]["reserved_first"]), Decimal("1.2"))
        items = [{"id": lot.pk, "free": qty, "reserved": used}
                 for lot, qty, used in [(self.labels, "5", "0"), (self.ink, "0", "0"),
                                        (stamp, "0.0001", "0"), (toner, "1,925", "1.2")]]
        body = {"action": "save", "revision": sheet["revision"], "items": items}
        self.assertEqual(self.send(body).status_code, 200)
        self.assertEqual(self.balance(toner), (10, Decimal("1.2")))
        self.assertEqual(self.send(body).status_code, 409)
        self.assertTrue(self.send(self.post_body()).json()["created"])
        self.assertEqual(self.balance(self.labels)[0], 55)
        self.assertEqual(self.balance(self.ink)[0], 10)
        self.assertEqual(self.balance(stamp)[0], Decimal("999.9999"))
        self.assertEqual(self.balance(toner), (Decimal("6.875"), 0))
        self.assertEqual(Movement.objects.filter(worklog=self.work).count(), 4)

    def test_invalid_fractions_are_never_silently_rounded_or_converted(self):
        body = self.fact("0.3")
        for value in ("1.23456", "0,00001", "1.5,2", "-1", "1e2", "NaN", "1 мкл", "1000000000000", 0.1, True):
            body["items"][0]["free"] = value
            self.assertEqual(self.send(body).status_code, 400, value)
        self.assertEqual(self.send(self.fact("999999999999.9999", "0.0001")).status_code, 400)
        body["items"][0].update(free="0.5", unit="г")
        self.assertEqual(self.send(body).status_code, 400)
        self.assertFalse(WorkExpenseRequest.objects.exists())

    def test_all_stock_mass_and_volume_units_and_rounding_boundary(self):
        self.ink_plan.planned_qty = Decimal("1.2349")
        self.ink_plan.save()
        for unit in ("кг", "л", "г", "мкг", "мкл"):
            self.add_plan(Lot.objects.create(name=unit, unit=unit, quantity=5), "1.2349")
        self.assertEqual([r["suggested"] for r in self.sheet()["rows"]], ["0.4940"] * 6)
        other = WorkLog.objects.create(task=self.task, actor=self.executor, operation="Учёт", detail="Другая запись")
        self.line(self.ink, "0.8001", work=other)
        self.assertEqual(self.sheet()["rows"][0]["suggested"], "0.4348")
        self.assertTrue(post_expense(other.pk, self.leader))
        self.assertEqual(self.sheet()["rows"][0]["suggested"], "0.4348")

    def test_volume_plan_stops_inline_posting_in_admin(self):
        self.lot = self.ink
        self.grant(self.executor)
        self.assertEqual(self.client_work(self.executor).status_code, 302)
        self.assertEqual(WorkLog.objects.get(operation="Client operation").expense_request.status, "pending")
        self.assertEqual(self.balance(self.ink)[0], 10)

    def test_admin_plan_accepts_decimal_comma_and_point(self):
        url = reverse("admin:lab_taskmaterialplan_change", args=[self.ink_plan.pk])
        for text in ("2,0125", "2.0125"):
            response = self.client.post(url, {
                "planned_qty": text, "distribution": "share", "active": "on", "note": "", "_save": "Save",
            })
            self.assertEqual(response.status_code, 302)
            self.ink_plan.refresh_from_db()
            self.assertEqual(self.ink_plan.planned_qty, Decimal("2.0125"))


@skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL row locking")
class ConcurrentConsumablesTests(UsageFixtures, TransactionTestCase):
    def test_concurrent_edits_and_repeated_confirmation(self):
        clients = [Client(), Client()]
        for client in clients:
            client.force_login(self.leader)

        def run(pair):
            client, body = pair
            try:
                response = client.post(self.url, body, content_type="application/json")
                return response.status_code, response.json().get("created", False)
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            edits = list(pool.map(run, zip(clients, [self.save_body("5"), self.save_body("6")])))
            self.assertEqual(sorted(status for status, _ in edits), [200, 409])
            quantity = self.work.expense_lines.get().qty
            confirms = list(pool.map(run, zip(clients, [self.post_body(), self.post_body()])))
            self.assertEqual(sorted(confirms), [(200, False), (200, True)])
        self.assertEqual(self.balance(self.labels)[0], 60 - quantity)
        self.assertEqual(Movement.objects.filter(worklog=self.work).count(), 1)
