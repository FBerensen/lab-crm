"""Учёт выданных материалов по готовым итогам. Расчёт бланка и экспорт заменены заглушками."""
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from unittest import skipUnless
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.db import connection, connections
from django.test import Client, TestCase, TransactionTestCase
from django.urls import reverse

from lab.models import AssaySetup, FormStockLink, Lot, Movement, WorkExpenseRequest, WorkLog
from lab.worklog6 import post_expense


def line(name, total):
    return {
        "name": name, "total_volume_ul": total,
        "reagent_hint": "", "unit_mode": "fixed", "stock_conc": 0, "final_conc": 0, "volume_per_rxn_ul": 0,
    }


class FormStockFixture:
    def setUp(self):
        super().setUp()
        self.rows = [line("Чернила", "1250")]
        self.enterContext(patch("api.views.build_default_vniir_components", return_value=[]))
        self.enterContext(patch("api.views.calculate_vniir_master_mix", return_value={"balance_ok": True, "rows": self.rows}))
        self.export = self.enterContext(patch("assays.records.export_assay_to_author_folder", return_value="demo.xlsx"))
        user = get_user_model().objects
        self.lead = user.create_user("print-lead", is_staff=True, is_superuser=True)
        self.employee = user.create_user("print-worker", is_staff=True)
        self.client.force_login(self.lead)
        self.ink = Lot.objects.create(code="PRINT-1", name="Чернила", unit="мл", quantity=Decimal("10"))
        self.preview_url = reverse("form_stock")
        self.save_url = reverse("api_assays")

    def review(self, links=None):
        response = self.client.post(self.preview_url, {"links": links or {}}, content_type="application/json")
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()

    def receipt(self, *, links=None, changes=None):
        return {"form_stock": {"uid": str(uuid4()), "links": links or {}, "changes": changes or {},
                               "revision": self.review(links)["revision"]}, "title": "Учёт печати"}

    def save(self, body):
        return self.client.post(self.save_url, body, content_type="application/json")

    def assert_no_issue(self):
        self.ink.refresh_from_db()
        self.assertEqual(self.ink.quantity, Decimal("10"))
        for model in (WorkLog, Movement, AssaySetup, WorkExpenseRequest, FormStockLink):
            self.assertFalse(model.objects.exists(), model.__name__)


class FormStockTests(FormStockFixture, TestCase):
    def test_history_does_not_fetch_optional_jobs_or_the_reverse(self):
        with patch("api.views.available_expenses", return_value=[]) as jobs:
            self.assertEqual(self.client.get(self.save_url, {"history": 1}).json(), {"assays": []})
            jobs.assert_not_called()
            self.assertEqual(self.client.get(self.save_url, {"expenses": 1}).json(), {"expenses": []})
            jobs.assert_called_once_with(self.lead)

    def test_find_stock_by_russian_name(self):
        response = self.client.get(self.preview_url, {"q": "чеРН"})
        self.assertEqual([lot["id"] for lot in response.json()["lots"]], [self.ink.pk])

    def test_preview_by_name_and_code_groups_duplicates_ignores_zero_and_has_no_side_effects(self):
        self.rows += [line(" Чернила ", "50"), line("PRINT-1", "25"), line("Прочее", "0")]
        preview = self.review()
        self.assertTrue(preview["can_post"])
        self.assertEqual([(r["label"], Decimal(r["total"]), r["lot"]["id"]) for r in preview["rows"]],
                         [("Чернила", 1300, self.ink.pk), ("PRINT-1", 25, self.ink.pk)])
        self.assert_no_issue()
        self.export.assert_not_called()
        response = self.save(self.receipt())
        self.assertEqual(response.status_code, 201, response.content)
        work = WorkLog.objects.get()
        self.assertEqual(response.json()["expense"], {"worklog": work.pk, "posted": True})
        self.assertEqual((work.actor, work.task), (self.lead, None))
        self.assertEqual(work.expense_request.assay_id, response.json()["id"])
        self.assertEqual(work.expense_lines.get().qty, Decimal("1.325"))
        self.assertEqual(Movement.objects.get().qty, Decimal("1.325"))
        self.ink.refresh_from_db()
        self.assertEqual(self.ink.quantity, Decimal("8.675"))

    def test_ambiguous_names_require_a_choice_and_remember_it_only_for_the_author(self):
        second = Lot.objects.create(name="Чернила", unit="мл", quantity=10)
        row, = self.review()["rows"]
        self.assertTrue(row["ambiguous"])
        self.assertIsNone(row["lot"])
        self.assertEqual(self.save(self.receipt()).status_code, 400)
        links = {"Чернила": second.pk}
        body = self.receipt(links=links)
        self.assert_no_issue()
        self.assertEqual(self.save(body).status_code, 201)
        self.assertEqual(FormStockLink.objects.get().lot_id, second.pk)
        self.assertEqual(AssaySetup.objects.get().components.get().lot_id, second.pk)
        self.assertEqual(self.review()["rows"][0]["lot"]["id"], second.pk)
        self.client.force_login(self.employee)
        self.assertIsNone(self.review()["rows"][0]["lot"])

    def test_adjustment_decimal_comma_exact_conversions_and_zero_exclusion(self):
        paint = Lot.objects.create(name="Краска", unit="мкл", quantity=10)
        lacquer = Lot.objects.create(name="Лак", unit="л", quantity=1)
        self.rows += [line("Краска", "1.5"), line("Лак", "100"), line("Не со склада", "1")]
        body = self.receipt(changes={"Чернила": "1275,1", "Краска": "0.0001", "Не со склада": "0"})
        self.assertEqual(self.save(body).status_code, 201)
        self.assertEqual(dict(Movement.objects.values_list("lot_id", "qty")),
                         {self.ink.pk: Decimal("1.2751"), paint.pk: Decimal("0.0001"), lacquer.pk: Decimal("0.0001")})
        snapshot = WorkExpenseRequest.objects.get().estimate["rows"]
        ink = next(row for row in snapshot if row["id"] == self.ink.pk)
        self.assertEqual(Decimal(ink["suggested"]), Decimal("1.25"))
        self.assertEqual(Decimal(ink["actual"]), Decimal("1.2751"))

    def test_volume_cannot_charge_weight_or_pieces(self):
        for unit in ("г", "шт"):
            lot = Lot.objects.create(name="Упаковка", unit=unit, quantity=10)
            self.assertEqual(self.save(self.receipt(links={"Чернила": lot.pk})).status_code, 400)
        self.assertEqual(self.client.get(self.preview_url, {"q": "Упаковка"}).json()["lots"], [])
        self.assert_no_issue()

    def test_nonrepresentable_or_invalid_adjustment_and_all_zero_rejected(self):
        for bad in ("0.01", "-1", "1e2", "0", "NaN", "1.00001", True):
            with self.subTest(value=bad):
                self.assertEqual(self.save(self.receipt(changes={"Чернила": bad})).status_code, 400)
        self.assertEqual(self.save(self.receipt(changes={"Подмена": "1"})).status_code, 400)
        self.assert_no_issue()

    def test_repeated_uid_is_not_a_second_expense_even_with_current_preview(self):
        body = self.receipt()
        self.assertEqual(self.save(body).status_code, 201)
        self.assertEqual(self.save(body).status_code, 409)
        body["form_stock"]["revision"] = self.review()["revision"]
        self.assertEqual(self.save(body).status_code, 409)
        self.assertEqual(self.export.call_count, 1)
        self.assertEqual(AssaySetup.objects.count(), 1)
        self.assertEqual(Movement.objects.count(), 1)
        self.assertEqual(WorkLog.objects.count(), 1)

    def test_revision_invalidated_by_another_user_stock_change_or_different_totals(self):
        body = self.receipt()
        self.client.force_login(self.employee)
        self.assertEqual(self.save(body).status_code, 409)
        self.client.force_login(self.lead)
        self.rows[0]["total_volume_ul"] = "1200"
        self.assertEqual(self.save(body).status_code, 409)
        body = self.receipt()
        self.ink.quantity = Decimal("9")
        self.ink.save()
        self.assertEqual(self.save(body).status_code, 409)
        self.assertFalse(Movement.objects.exists())
        self.assertFalse(AssaySetup.objects.exists())
        self.export.assert_not_called()

    def test_student_always_waits_for_approval(self):
        self.lead.groups.add(Group.objects.get_or_create(name="Стажёры")[0])
        self.assertFalse(self.review()["can_post"])
        result = self.save(self.receipt())
        self.assertEqual(result.status_code, 201)
        self.assertFalse(result.json()["expense"]["posted"])
        self.assertEqual(WorkExpenseRequest.objects.get().status, "pending")
        self.assertFalse(Movement.objects.exists())
        approver = get_user_model().objects.create_user("print-approver", is_staff=True, is_superuser=True)
        self.assertTrue(post_expense(result.json()["expense"]["worklog"], approver))
        self.assertEqual(Movement.objects.get().actor, approver)

    def test_editing_pending_receipt_keeps_original_baseline_and_source(self):
        self.client.force_login(self.employee)
        result = self.save(self.receipt(changes={"Чернила": "1200"}))
        self.assertEqual(result.status_code, 201)
        work_id = result.json()["expense"]["worklog"]
        url = reverse("work_consumables", args=[work_id])
        for value in ("1.125", "1.05"):
            sheet = self.client.get(url).json()
            self.assertTrue(sheet["editable"])
            body = {"action": "save", "revision": sheet["revision"],
                    "items": [{"id": self.ink.pk, "free": value, "reserved": "0"}]}
            self.assertEqual(self.client.post(url, body, content_type="application/json").status_code, 200)
            estimate = WorkExpenseRequest.objects.get(worklog_id=work_id).estimate
            self.assertEqual(estimate["source"], "form")
            self.assertEqual(Decimal(estimate["rows"][0]["suggested"]), Decimal("1.25"))
            self.assertEqual(Decimal(estimate["rows"][0]["actual"]), Decimal(value))
        self.assertFalse(Movement.objects.exists())
        self.assertTrue(post_expense(work_id, self.lead))
        self.assertEqual(Movement.objects.get().qty, Decimal("1.05"))
        row, = self.client.get(url).json()["rows"]
        self.assertEqual(Decimal(row["baseline"]), Decimal("1.25"))

    def test_non_staff_cannot_preview_or_post(self):
        body = self.receipt()
        self.client.force_login(get_user_model().objects.create_user("outside"))
        self.assertEqual(self.client.get(self.preview_url).status_code, 403)
        self.assertEqual(self.client.post(self.preview_url, {}, content_type="application/json").status_code, 403)
        self.assertEqual(self.save(body).status_code, 403)
        self.assert_no_issue()

    def test_free_only_and_released_stock(self):
        self.ink.reserved = Decimal("9")
        self.ink.save()
        self.assertEqual(self.save(self.receipt()).status_code, 400)
        self.ink.reserved = Decimal("0")
        self.ink.released = False
        self.ink.save()
        self.assertEqual(self.save(self.receipt()).status_code, 400)
        self.assert_no_issue()
        self.export.assert_not_called()

    def test_shortage_across_combined_rows_blocks_entire_document(self):
        self.rows.append(line("PRINT-1", "9000"))
        self.assertEqual(self.save(self.receipt()).status_code, 400)
        self.assert_no_issue()
        self.export.assert_not_called()

    def test_export_failure_rolls_back_document_mapping_and_balance(self):
        self.export.side_effect = OSError("test")
        body = self.receipt(links={"Чернила": self.ink.pk})
        with self.assertLogs("api.views", level="ERROR"):
            self.assertEqual(self.save(body).status_code, 500)
        self.assert_no_issue()

    def test_cannot_mix_expense_sources(self):
        self.assertEqual(self.save({**self.receipt(), "expense": {}}).status_code, 400)
        self.assert_no_issue()


@skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL row locking")
class ConcurrentFormStockTests(FormStockFixture, TransactionTestCase):
    def test_two_clients_same_uid_create_one_document(self):
        clients = [Client(), Client()]
        for client in clients:
            client.force_login(self.lead)
        body = self.receipt()

        def send(client):
            try:
                return client.post(self.save_url, body, content_type="application/json").status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sorted(pool.map(send, clients)), [201, 409])
        self.assertEqual(self.export.call_count, 1)
        self.assertEqual(AssaySetup.objects.count(), 1)
        self.assertEqual(WorkLog.objects.count(), 1)
        self.assertEqual(Movement.objects.count(), 1)
        self.ink.refresh_from_db()
        self.assertEqual(self.ink.quantity, Decimal("8.75"))
