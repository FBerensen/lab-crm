from decimal import Decimal

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from lab.models import Lot, Movement, Sample, TaskMaterialPlan, WorkLog
from worklog.tests.test_stage_expenses import Fixtures


class PassportExpenseTests(Fixtures, TestCase):
    def setUp(self):
        super().setUp()
        self.plan = TaskMaterialPlan.objects.create(
            task=self.task, lot=self.lot, planned_qty=Decimal("3.5"),
            created_by=self.executor, updated_by=self.executor,
        )
        self.item = self.line(qty="1.25")
        self.other = Sample.objects.create(series="QA", number="2", project=self.project, kind="Другое")
        self.task.samples.add(self.other)
        self.client.force_login(self.leader)
        self.url = reverse("passport_expenses", args=[self.sample.pk])
        self.other_url = reverse("passport_expenses", args=[self.other.pk])

    def approve(self, body, url=None):
        return self.client.post(url or self.url, body, content_type="application/json")

    def approval(self):
        row, = self.client.get(self.url).json()["entries"]["rows"]
        return {"worklog": row["id"], "revision": row["revision"]}

    def test_plans_cover_the_task_and_entries_only_explicitly_linked_samples(self):
        self.task.sample = self.sample
        self.task.save()
        response = self.client.get(self.other_url)
        self.assertIn("no-store", response.headers["Cache-Control"])
        data = response.json()
        plan, = data["plans"]["rows"]
        self.assertEqual(plan["samples"], 2)
        self.assertEqual(Decimal(plan["quantity"]), Decimal("3.5"))
        self.assertEqual(plan["unit"], self.lot.unit)
        self.assertEqual(data["entries"]["total"], 0)
        self.assertEqual(self.approve(self.approval(), self.other_url).status_code, 404)
        self.work.samples.add(self.other)
        self.assertEqual(self.client.get(self.url).json()["plans"]["total"], 1)
        entry, = self.client.get(self.other_url).json()["entries"]["rows"]
        self.assertEqual(entry["samples"], 2)
        self.assertEqual(entry["actor"], self.executor.username)
        self.assertEqual(entry["status"], "pending")
        line, = entry["lines"]
        self.assertEqual(Decimal(line["requested"]), Decimal("1.25"))
        self.assertIsNone(line["posted"])
        self.assertEqual(self.balance()[0], Decimal(10))

    def test_approval_is_once_for_the_whole_group(self):
        self.work.samples.add(self.other)
        body = self.approval()
        self.assertTrue(self.approve(body).json()["created"])
        self.assertFalse(self.approve(body).json()["created"])
        self.assertEqual(Movement.objects.filter(worklog=self.work).count(), 1)
        self.assertEqual(self.balance()[0], Decimal("8.75"))
        entry, = self.client.get(self.other_url).json()["entries"]["rows"]
        self.assertEqual(entry["status"], "posted")
        self.assertEqual(entry["posted_by"], self.leader.username)
        self.assertEqual(Decimal(entry["lines"][0]["posted"]), Decimal("1.25"))
        self.assertNotIn("revision", entry)

    def test_changed_amount_or_members_require_fresh_review(self):
        body = self.approval()
        self.item.qty = Decimal("2.5")
        self.item.save()
        self.assertEqual(self.approve(body).status_code, 409)
        body = self.approval()
        self.work.samples.add(self.other)
        self.assertEqual(self.approve(body).status_code, 409)
        self.assertEqual(self.balance()[0], Decimal(10))
        self.assertTrue(self.approve(self.approval()).json()["created"])

    def test_failure_leaves_all_lines_pending(self):
        lot = Lot.objects.create(name="Другая партия", unit="шт", quantity=Decimal("1"))
        self.line(lot=lot, qty="2")
        self.assertEqual(self.approve(self.approval()).status_code, 400)
        self.assertEqual(self.balance()[0], Decimal(10))
        self.assertFalse(Movement.objects.filter(worklog=self.work).exists())
        self.assertEqual(self.work.expense_request.status, "pending")

    def test_visibility_and_posting_use_the_journal_roles(self):
        body = self.approval()
        self.client.force_login(self.executor)
        data = self.client.get(self.url).json()
        self.assertFalse(data["approver"])
        self.assertNotIn("revision", data["entries"]["rows"][0])
        self.assertEqual(self.approve(body).status_code, 403)
        self.grant(self.student)
        self.client.force_login(self.student)
        data = self.client.get(self.url).json()
        self.assertEqual(data["entries"]["total"], 0)
        self.assertEqual(data["plans"]["total"], 0)
        self.assertEqual(self.approve(body).status_code, 403)
        self.client.force_login(self.stock)
        self.assertTrue(self.approve(self.approval()).json()["created"])
        member = get_user_model().objects.create_user("ordinary")
        member.groups.add(Group.objects.get_or_create(name="Наццентр")[0])
        self.client.force_login(member)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.client.logout()
        self.assertEqual(self.client.get(self.url).status_code, 401)

    def test_corrections_and_pagination_preserve_scope_with_bounded_queries(self):
        for i in range(8):
            work = WorkLog.objects.create(
                actor=self.executor, task=self.task, correction_of=self.work,
                operation=f"Исправление {i}", detail="Отдельный расход",
            )
            work.samples.add(self.sample)
            self.line(work=work)
        with CaptureQueriesContext(connection) as queries:
            data = self.client.get(self.url).json()
        self.assertLessEqual(len(queries), 12)
        self.assertEqual(data["entries"]["total"], 9)
        self.assertEqual(len(data["entries"]["rows"]), 8)
        self.assertEqual(data["entries"]["rows"][0]["correction_of"], self.work.pk)
        last, = self.client.get(self.url, {"page": 2}).json()["entries"]["rows"]
        self.assertEqual(last["id"], self.work.pk)
