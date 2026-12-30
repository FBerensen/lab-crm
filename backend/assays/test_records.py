from datetime import timedelta
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from openpyxl import load_workbook

from lab.models import AssaySetup, MarkerDocument


class RecordTests(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(self.settings(MEDIA_ROOT=self.root))
        user = get_user_model()
        self.author = user.objects.create_user("test_owner", is_staff=True, first_name="Мария")
        self.other = user.objects.create_user("test_staff", is_staff=True)
        self.manager = user.objects.create_user("test_super", is_staff=True, is_superuser=True)
        self.client.force_login(self.author)
        self.doc = MarkerDocument.objects.create(
            crop="Горох", marker="DEMO", title="Учебный", kind="restriction", version="1",
            state="current", author=self.author, reviewer=self.manager, reviewed_at=timezone.now(),
        )
        self.body = {
            "assay_type": "restriction", "document_id": self.doc.pk, "title": "Учёт",
            "samples_count": 8, "block_ref": "=1+2", "program_notes": "Лист 12",
            "paper_ref": "Ж-48", "actual_day": (timezone.localdate() - timedelta(days=1)).isoformat(),
        }

    def submit(self, **overrides):
        return self.client.post("/api/assays/", {**self.body, **overrides}, content_type="application/json")

    def book(self, url):
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertIn("attachment", response["Content-Disposition"])
        return load_workbook(BytesIO(b"".join(response.streaming_content))).active

    @patch("api.views.calculate_vniir_master_mix", side_effect=AssertionError)
    def test_distinct_restriction_record_and_author_access(self, unused):
        result = self.submit()
        self.assertEqual(result.status_code, 201, result.content)
        record = AssaySetup.objects.get()
        self.assertEqual(record.actor, self.author)
        self.assertEqual(record.actual_day.isoformat(), self.body["actual_day"])
        self.assertFalse(record.components.exists())
        self.assertEqual(record.document, self.doc)
        url = result.json()["download"]
        ws = self.book(url)
        self.assertEqual(ws["B5"].value, "=1+2")
        self.assertEqual(ws["B5"].data_type, "s")
        self.assertIn("Горох", ws["B4"].value)
        self.assertEqual(ws["B9"].value, "Мария")
        self.assertNotIn("MASTERMIX", str(list(ws.values)))
        self.client.force_login(self.other)
        history = self.client.get("/api/assays/?history=1").json()["assays"][0]
        self.assertIsNone(history["download"])
        self.assertFalse(history["journal_file_path"])
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.force_login(self.manager)
        self.assertEqual(self.book(url)["B8"].value, "Лист 12")
        AssaySetup.objects.update(journal_file_path="../other.xlsx")
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_bad_version_date_or_stock_request_cannot_create_record(self):
        for changes in [
            {"assay_type": "pcr"}, {"samples_count": 0}, {"form_stock": {}}, {"expense": {}},
            {"actual_day": (timezone.localdate() + timedelta(days=1)).isoformat()},
            {"actual_day": "ошибка"}, {"document_id": False}, {"title": None},
        ]:
            self.assertEqual(self.submit(**changes).status_code, 400, changes)
        MarkerDocument.objects.filter(pk=self.doc.pk).update(state="archived")
        self.assertEqual(self.submit().status_code, 400)
        self.assertFalse(AssaySetup.objects.exists())
        self.assertEqual(list(self.root.rglob("*.xlsx")), [])

    @patch("api.views.calculate_vniir_master_mix")
    def test_sheet_uses_user_text_and_no_static_equipment(self, calculate):
        calculate.return_value = {"balance_ok": True, "rows": [{
            "name": "=1+1", "reagent_hint": "Марка", "unit_mode": "fixed",
            "stock_conc": 0, "final_conc": 0, "volume_per_rxn_ul": 0,
        }]}
        result = self.submit(assay_type="pcr", document_id=None, program_notes="=1+3")
        self.assertEqual(result.status_code, 201, result.content)
        ws = self.book(result.json()["download"])
        self.assertIn("ВИР им. Н.И. Вавилова", ws["A1"].value)
        self.assertEqual(ws["A17"].data_type, "s")
        self.assertEqual(ws["B17"].value, "Марка")
        self.assertEqual(ws["I17"].value, "□")
        self.assertNotIn("Remarks", str(list(ws.values)))
        self.assertNotIn("C1000-1", str(list(ws.values)))
        self.assertEqual([c.data_type for row in ws for c in row if c.value == "=1+3"], ["s"])
