from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal
from io import BytesIO
from threading import Barrier

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.db import connections
from django.test import Client, TestCase, TransactionTestCase, skipUnlessDBFeature
from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook

from lab.models import Project, Sample
from users.models import Laboratory, LaboratoryMembership
from .models import NatCenterAccession as Accession, NatCenterBatch as Batch, NatCenterStageEvent as Event
from .test_imports import as_csv, as_xlsx


class TrackingTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        cls.member = users.create_user("worker")
        cls.other = users.create_user("colleague")
        cls.lead = users.create_user("supervisor", is_staff=True)
        cls.lead.groups.add(Group.objects.get_or_create(name="Руководители")[0])
        Group.objects.get_or_create(name="Наццентр")[0].user_set.add(cls.member, cls.other)
        cls.lab = Laboratory.objects.create(name="Тестовая лаборатория")
        for user in [cls.member, cls.other, cls.lead]:
            LaboratoryMembership.objects.create(user=user, laboratory=cls.lab)
        project = Project.objects.create(title="Учёт", kind="Проект", manager=cls.lead)
        cls.sample = Sample.objects.create(series="NC", number="1", kind="Другое", project=project)
        cls.primary = Accession.objects.create(
            crop="Пшеница", crop_key="пшеница", catalog_number="0007", variety="Сорт А", created_by=cls.lead,
        )
        cls.secondary = Accession.objects.create(
            crop="Ячмень", crop_key="ячмень", catalog_number="0007", variety="Сорт Б", created_by=cls.lead,
        )
        cls.legacy = Accession.objects.create(
            crop="Тест", crop_key="тест", catalog_number="К-002", variety="Контрольный", created_by=cls.lead,
        )

    def setUp(self):
        self.client.force_login(self.member)

    def post(self, url, data, expected):
        response = self.client.post(reverse(url), data, content_type="application/json")
        self.assertEqual(response.status_code, expected, response.content[:500])
        return response.json()

    def register(self, code="001", **fields):
        data = {"code": code, "crop": self.primary.crop, "catalog_number": self.primary.catalog_number, **fields}
        self.assertEqual(self.post("natcenter_samples", data, 201), {"created": 1, "skipped": 0})
        return Batch.objects.get(intake_code=code.strip())

    def board(self, **params):
        return self.client.get(reverse("natcenter_samples"), params).json()

    def mark(self, batch, stage, status="done", expected=200, **extra):
        data = {
            "id": batch.pk, "revision": batch.revision, "stage": stage, "status": status,
            "catalog_number": batch.accession.catalog_number if batch.accession_id else "", **extra,
        }
        result = self.post("natcenter_stage", data, expected)
        batch.refresh_from_db()
        return result

    def history(self, batch):
        return self.client.get(reverse("natcenter_history"), {"id": batch.pk}).json()["events"]

    def upload(self, file, action="preview", expected=200, **fields):
        file.seek(0)
        response = self.client.post(reverse("natcenter_import"), {"file": file, "action": action, **fields})
        self.assertEqual(response.status_code, expected, response.content[:500])
        return response.json()

    def test_team_work_on_behalf_of_colleagues_is_counted_once(self):
        batch = self.register()
        self.mark(batch, "extraction", actor_participated=False, team_ids=[self.other.pk, self.lead.pk])
        entry = self.history(batch)[0]
        self.assertEqual(entry["actor"], self.member.username)
        self.assertFalse(entry["actor_participated"])
        self.assertCountEqual(entry["teammates"], [self.other.username, self.lead.username])
        self.assertNotEqual(batch.extracted_by, self.member)
        self.assertEqual(self.board()["rows"][0]["marks"]["extraction"]["team_ids"],
                         sorted([self.other.pk, self.lead.pk]))
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(reverse("natcenter_personal")).json()["total"], 1)
        self.client.force_login(self.lead)
        summary = self.client.get(reverse("natcenter_stats")).json()
        self.assertEqual(summary["totals"]["extraction"], 1)
        self.assertEqual(self.client.get(reverse("api_natcenter")).json()["batches"][0]["extracted_by"],
                         "colleague, supervisor")
        self.assertEqual(summary["teams"][0]["done"], 1)
        self.assertEqual({row["username"]: row["done"] for row in summary["rows"]},
                         {"worker": 0, "colleague": 1, "supervisor": 1})
        self.client.force_login(self.member)
        self.mark(batch, "extraction", team_ids=[self.other.pk])
        self.assertEqual(batch.events.count(), 2)
        self.assertEqual(batch.events.filter(current=True).count(), 1)
        self.assertEqual(batch.extracted_by, self.member)

    def test_only_active_colleagues_can_participate_and_invalid_team_rolls_back(self):
        user = get_user_model().objects
        disabled = user.create_user("disabled", is_active=False, is_staff=True)
        other = user.create_user("without_access")
        team = self.client.get(reverse("natcenter_team")).json()["users"]
        self.assertCountEqual([row["id"] for row in team], [self.lead.pk, self.other.pk])
        batch = self.register()
        for ids in ([self.member.pk], [disabled.pk], [other.pk], [self.other.pk, self.other.pk], ["1"], [True], {}):
            self.mark(batch, "fixation", team_ids=ids, expected=400)
        self.mark(batch, "fixation", actor_participated=False, expected=400)
        self.mark(batch, "fixation", status="failed", team_ids=[self.other.pk], expected=400)
        self.assertEqual(batch.revision, 0)
        self.assertFalse(batch.events.exists())

    def test_registration_does_not_invent_extraction_or_create_catalog_sample(self):
        batch = self.register("  НЦ  01 ", notes=" Заметка ", registered_by=self.lead.pk)
        self.assertIsNone(batch.extracted_on)
        self.assertIsNone(batch.extracted_by)
        self.assertEqual(batch.registered_by, self.member)
        self.assertEqual(batch.accession, self.primary)
        self.assertEqual(batch.verified_by, self.member)
        self.assertIsNotNone(batch.verified_at)
        self.assertIsNone(batch.sample)
        self.assertEqual(Sample.objects.count(), 1)
        self.assertEqual(batch.notes, "Заметка")
        self.assertEqual(self.history(batch), [])
        result = self.board(q="пШеНиЦА")
        self.assertEqual(result["counts"], dict(all=1, complete=0, failed=0, unfinished=1, germination=1,
                                                fixation=1, extraction=1, measurement=1, unverified=0))
        self.assertTrue(all(m["status"] == "pending" for m in result["rows"][0]["marks"].values()))
        self.post("natcenter_samples", {"code": "нц 01", "crop": "Ячмень", "catalog_number": "0007"}, 400)
        for data in ({"code": "2", "crop": ""}, {"code": " "}, {"code": "B" * 121}):
            self.post("natcenter_samples", {"crop": "Пшеница", "catalog_number": "0007", **data}, 400)
        self.client.force_login(self.lead)
        self.assertEqual(self.client.get(reverse("api_natcenter")).json()["total"], 0)

    def test_lookup_and_registration_require_exact_crop_and_number(self):
        for entry in (self.primary, self.secondary, self.legacy):
            data = {"crop": entry.crop.upper(), "catalog_number": entry.catalog_number}
            self.assertEqual(self.post("natcenter_lookup", data, 200), {
                "crop": entry.crop, "catalog_number": entry.catalog_number, "variety": entry.variety,
            })
        for crop, number in [
            ("Пшеница", "7"), ("Тест", "0007"), ("Тест", "K-002"),  # Латинская K вместо кириллической К.
            ("Тест", "к-002"), ("Пшеница", 7), ("Пшеница", ""),
        ]:
            with self.subTest(crop=crop, number=number):
                data = {"crop": crop, "catalog_number": number}
                self.post("natcenter_lookup", data, 400)
                self.post("natcenter_samples", {"code": "Не принят", **data}, 400)
        self.post("natcenter_samples", {"code": "Без номера", "crop": "Пшеница"}, 400)
        self.assertFalse(Batch.objects.exists())
        first = self.register(crop="  ПШЕНИЦА ", accession_id=self.secondary.pk, verified_by=self.lead.pk)
        second = self.register("002", crop="Ячмень")
        self.assertEqual((first.accession, second.accession), (self.primary, self.secondary))
        self.assertEqual(first.verified_by, self.member)
        self.assertEqual(first.crop, self.primary.crop)
        self.assertEqual(self.board(q="0007")["total"], 2)
        self.assertEqual(self.board(q="сОрТ б")["rows"][0]["id"], second.pk)

    def test_variety_mismatch_rejected_and_missing_name_filled_from_catalog(self):
        self.post("natcenter_samples", {
            "code": "A", "crop": "Пшеница", "catalog_number": "0007", "variety": "Сорт Б",
        }, 400)
        text = "Код;Культура;ВИР;Сорт\nA;Пшеница;0007;Сорт Б\nB;Ячмень;0007;[Не указано]\n"
        preview = self.upload(as_csv(text))
        self.assertEqual((preview["valid"], preview["invalid"]), (1, 1))
        self.assertIn("не совпадает", preview["rows"][0]["error"])
        self.assertEqual(preview["rows"][1]["variety"], self.secondary.variety)
        self.assertFalse(Batch.objects.exists())

    def test_only_lead_can_preview_and_load_the_catalog(self):
        file = as_csv("№ кат. ВИР;Название\n002;Синтетический\n")
        fields = {"kind": "catalog", "crop": "Пример"}
        for user in (self.member, get_user_model().objects.create_user("plain_staff", is_staff=True)):
            self.client.force_login(user)
            self.upload(file, expected=403, **fields)
            self.upload(file, "commit", 403, **fields)
        self.client.force_login(self.lead)
        preview = self.upload(file, **fields)
        self.assertEqual((preview["valid"], preview["invalid"]), (1, 0))
        self.assertFalse(Accession.objects.filter(crop="Пример").exists())
        self.upload(file, "commit", 409, **fields)
        self.upload(file, "commit", 409, token=preview["token"], kind="catalog", crop="Другой")
        result = self.upload(file, "commit", 201, token=preview["token"], **fields)
        self.assertEqual(result, {"created": 1, "skipped": 0})
        entry = Accession.objects.get(crop_key="пример", catalog_number="002")
        self.assertEqual((entry.created_by, entry.variety), (self.lead, "Синтетический"))
        self.assertFalse(Batch.objects.exists())
        self.assertEqual(self.upload(file, **fields)["invalid"], 1)

    def test_catalog_duplicates_and_conflicts_do_not_replace_existing_names(self):
        self.client.force_login(self.lead)
        file = as_csv("ВИР;Сорт;Культура\n0007;Новый;Пшеница\n88;Один;Тест\n88;Два;ТЕСТ\n88;Два;Ячмень")
        preview = self.upload(file, kind="catalog")
        self.assertEqual([r["row"] for r in preview["rows"] if r["error"]], [2, 3, 4])
        self.assertEqual(preview["valid"], 1)
        self.upload(file, "commit", 400, kind="catalog", token=preview["token"])
        self.primary.refresh_from_db()
        self.assertEqual(self.primary.variety, "Сорт А")
        self.assertFalse(Accession.objects.filter(catalog_number="88").exists())

    def test_wrong_number_cannot_change_stage_or_revision(self):
        batch = self.register()
        for number in ("", "7", "0008", 7):
            self.mark(batch, "fixation", expected=400, catalog_number=number)
        self.assertEqual(batch.revision, 0)
        self.assertFalse(batch.events.exists())
        self.mark(batch, "fixation")
        self.assertEqual(batch.revision, 1)

    def test_stages_can_be_completed_by_different_users_and_history_preserves_failure(self):
        batch = self.register()
        self.register("002", crop="Ячмень")
        self.mark(batch, "germination")
        self.mark(batch, "fixation")
        self.mark(batch, "extraction", "failed", comment="Повтор", actor=self.lead.pk)
        self.assertIsNone(batch.extracted_on)
        self.assertEqual(self.board(filter="failed")["total"], 1)
        self.assertEqual(self.board(filter="extraction")["total"], 2)
        self.assertEqual(self.board(filter="fixation")["total"], 1)
        self.assertEqual(self.board(q="Ячмень")["counts"]["failed"], 0)
        self.client.force_login(self.other)
        self.mark(batch, "extraction", "pending", 403)
        self.mark(batch, "extraction")
        self.assertEqual(batch.extracted_by, self.other)
        self.assertEqual(batch.extracted_on, timezone.localdate())
        self.mark(batch, "measurement", concentration="0,00")
        self.assertEqual(batch.concentration_ng_ul, Decimal("0"))
        complete = self.board(filter="complete")
        self.assertEqual(complete["total"], 1)
        self.assertEqual(complete["counts"]["failed"], 0)
        self.assertEqual(complete["counts"]["extraction"], 1)
        self.assertEqual(complete["rows"][0]["marks"]["measurement"]["concentration"], "0.00")
        history = self.history(batch)
        self.assertEqual(len(history), 5)
        self.assertEqual(history[1]["actor"], "colleague")
        self.assertEqual(history[2]["actor"], "worker")
        self.assertEqual(history[2]["comment"], "Повтор")
        self.assertFalse(history[2]["current"])
        self.assertTrue(history[2]["at"])
        self.client.force_login(self.lead)
        qc = self.client.get(reverse("api_natcenter"), {"q": "001"}).json()["batches"][0]
        self.assertEqual(qc["extracted_by"], "colleague")
        self.assertEqual(qc["sample"], "001")
        self.assertEqual(qc["concentration_ng_ul"], "0.00")

    def test_stale_write_and_unauthorized_corrections_do_not_change_revision(self):
        batch = self.register()
        self.mark(batch, "extraction")
        self.mark(batch, "fixation", revision=0, expected=409)
        self.mark(batch, "extraction", expected=400)
        self.client.force_login(self.other)
        self.assertFalse(self.board()["rows"][0]["marks"]["extraction"]["can_correct"])
        for status in ("pending", "failed", "done"):
            self.mark(batch, "extraction", status, 403, comment="Test")
        self.assertEqual(batch.revision, 1)
        self.assertEqual(batch.events.count(), 1)
        self.client.force_login(self.lead)
        self.mark(batch, "extraction", "pending")
        self.assertIsNone(batch.extracted_by)
        self.assertIsNone(batch.extracted_on)
        self.assertEqual(self.history(batch)[0]["actor"], "supervisor")
        self.assertEqual(batch.events.filter(current=True).count(), 1)
        self.client.force_login(self.other)
        self.mark(batch, "extraction")
        self.assertEqual(batch.extracted_by, self.other)

    def test_lead_can_remove_but_cannot_replace_another_users_completed_mark(self):
        batch = self.register()
        self.mark(batch, "fixation", comment="Исходная отметка")
        self.client.force_login(self.lead)
        self.mark(batch, "fixation", "done", expected=403, comment="Другой комментарий")
        self.assertEqual(batch.revision, 1)
        original = batch.events.get()
        self.assertEqual((original.actor, original.comment), (self.member, "Исходная отметка"))
        self.assertTrue(original.current)
        self.mark(batch, "fixation", "pending")
        original.refresh_from_db()
        self.assertFalse(original.current)
        self.assertEqual(batch.events.get(current=True).actor, self.lead)
        self.assertEqual(batch.revision, 2)

    def test_measurement_optional_and_corrections(self):
        batch = self.register()
        for value in ("-1", "123.456", "a", "NaN", "1e90", "10000000", True, []):
            self.mark(batch, "measurement", concentration=value, expected=400)
        self.mark(batch, "measurement", "failed", concentration=1, expected=400)
        self.mark(batch, "fixation", concentration=1, expected=400)
        self.mark(batch, "fixation", "pending", expected=400)
        self.mark(batch, "bogus", expected=400)
        self.mark(batch, "measurement", "unknown", expected=400)
        self.assertEqual(batch.revision, 0)
        self.mark(batch, "measurement")
        self.assertIsNone(batch.concentration_ng_ul)
        self.assertEqual(self.board(filter="measurement")["total"], 0)
        self.mark(batch, "measurement", concentration="12,30")
        self.assertEqual(batch.concentration_ng_ul, Decimal("12.30"))
        self.mark(batch, "measurement", "pending")
        self.assertIsNone(batch.concentration_ng_ul)
        self.assertEqual(self.board(filter="measurement")["total"], 1)
        self.assertEqual(self.history(batch)[1]["concentration"], "12.30")

    def test_legacy_is_displayed_without_fabricated_data_and_duplicates_rejected(self):
        batch = Batch.objects.create(sample=self.sample, crop="Тест", extracted_by=self.lead,
                                     notes="Для QC", concentration_ng_ul=0)
        row = self.board(q="nc №1")["rows"][0]
        self.assertEqual(row["notes"], "")
        self.assertEqual(row["code"], self.sample.code)
        self.assertEqual(row["marks"]["fixation"]["status"], "pending")
        self.assertEqual(row["marks"]["extraction"]["actor"], "supervisor")
        self.assertNotIn("actor", row["marks"]["measurement"])
        self.assertEqual(self.board(filter="measurement")["total"], 0)
        self.assertEqual(len(self.history(batch)), 2)
        self.assertEqual(self.board(filter="unverified")["total"], 1)
        self.mark(batch, "germination", expected=400, catalog_number=self.legacy.catalog_number)
        self.assertEqual(batch.revision, 0)
        self.assertFalse(batch.events.exists())
        data = {"id": batch.pk, "revision": 0, "catalog_number": self.legacy.catalog_number,
                "variety": self.legacy.variety}
        self.post("natcenter_verify", data, 403)
        self.client.force_login(self.lead)
        self.post("natcenter_verify", {**data, "variety": "Ошибка"}, 400)
        self.post("natcenter_verify", {**data, "catalog_number": self.primary.catalog_number}, 400)
        self.post("natcenter_verify", {**data, "revision": 1}, 409)
        self.assertTrue(self.post("natcenter_verify", data, 200)["verified"])
        self.post("natcenter_verify", {**data, "revision": 1}, 409)
        batch.refresh_from_db()
        self.assertEqual((batch.accession, batch.verified_by, batch.revision), (self.legacy, self.lead, 1))
        self.assertIsNotNone(batch.verified_at)
        self.assertEqual(self.board(filter="unverified")["total"], 0)
        self.client.force_login(self.member)
        self.mark(batch, "extraction", "pending", 400)
        self.mark(batch, "measurement", concentration="3", expected=400)
        self.mark(batch, "germination")
        self.assertEqual(len(self.history(batch)), 3)
        self.post("natcenter_samples", {"code": "nc №1", "crop": "Тест", "catalog_number": "К-002"}, 400)

    def test_staff_can_save_qc_without_clearing_tracked_values(self):
        batch = self.register()
        self.mark(batch, "extraction")
        self.mark(batch, "measurement", concentration="5")
        self.client.force_login(self.lead)
        response = self.client.post(reverse("admin:lab_natcenterbatch_change", args=[batch.pk]), {
            "crop": batch.crop, "qc_status": "passed", "aliquots-TOTAL_FORMS": 0, "aliquots-INITIAL_FORMS": 0,
            "extracted_on": "2000-01-01", "concentration_ng_ul": "99", "extracted_by": self.lead.pk,
        })
        self.assertEqual(response.status_code, 302)
        batch.refresh_from_db()
        self.assertEqual(batch.extracted_by, self.member)
        self.assertEqual(batch.extracted_on, timezone.localdate())
        self.assertEqual(batch.concentration_ng_ul, Decimal("5"))
        self.assertEqual(batch.qc_status, "passed")
        self.assertEqual(batch.revision, 3)

    def test_preview_flags_duplicates_requires_explicit_skip_and_saves_only_valid_rows(self):
        self.register()
        file = as_csv(
            "Код;Культура;ВИР\n001;Пшеница;0007\nНц 1;Тест;К-002\nНЦ  1;Ячмень;0007\n"
            "002;Тест;К-002\n;Ячмень;0007\n003;Ячмень;7\n"
        )
        preview = self.upload(file)
        self.assertEqual((preview["total"], preview["valid"], preview["invalid"]), (6, 1, 5))
        self.assertEqual([r["row"] for r in preview["rows"] if r["error"]], [2, 3, 4, 6, 7])
        self.upload(file, "commit", 409, skip_invalid="1")
        self.upload(file, "commit", 400, token=preview["token"])
        self.upload(file, "commit", 400, token=preview["token"], skip_invalid="0")
        self.assertEqual(Batch.objects.count(), 1)
        result = self.upload(file, "commit", 201, token=preview["token"], skip_invalid="1")
        self.assertEqual(result, {"created": 1, "skipped": 5})
        self.assertEqual(Batch.objects.count(), 2)
        self.assertEqual(Batch.objects.get(intake_code="002").accession, self.legacy)
        self.upload(as_csv("Неправильный заголовок"), expected=400)

    def test_commit_rejects_missing_token_changed_file_and_another_users_preview(self):
        file = as_csv("Код;Культура;ВИР\n001;Пшеница;0007")
        self.upload(file, "commit", 409)
        token = self.upload(file)["token"]
        self.upload(file, "commit", 409, token=token + "x")
        self.upload(as_csv("Код;Культура;ВИР\n002;Пшеница;0007"), "commit", 409, token=token)
        self.client.force_login(self.other)
        self.upload(file, "commit", 409, token=token)
        self.assertFalse(Batch.objects.exists())

    def test_changed_catalog_invalidates_previous_preview(self):
        file = as_csv("Код;Культура;ВИР\n001;Пшеница;0007")
        preview = self.upload(file)
        Accession.objects.filter(pk=self.primary.pk).update(variety="Пересмотрено")
        self.upload(file, "commit", 409, token=preview["token"], skip_invalid="1")
        self.assertFalse(Batch.objects.exists())

    def test_selected_sheet_must_match_preview_and_date_errors_cannot_be_auto_filled(self):
        book = load_workbook(BytesIO(self.client.get(reverse("natcenter_template")).content))
        book.active.title = "Первый"
        book.active.append(["X-01", "Пшеница", "0007", date(2020, 1, 2)])
        book.active.append(["X-02", "Ячмень", "0007", ""])
        book.copy_worksheet(book.active).title = "Второй"
        file = as_xlsx(book)
        self.assertEqual(self.upload(file), {"sheets": ["Первый", "Второй"]})
        preview = self.upload(file, sheet="Первый")
        self.assertEqual((preview["valid"], preview["invalid"]), (1, 1))
        self.assertIn("дата", preview["rows"][0]["error"])
        confirmed = {"token": preview["token"], "skip_invalid": "1"}
        self.upload(file, "commit", 400, **confirmed)
        self.upload(file, "commit", 409, sheet="Второй", **confirmed)
        self.assertFalse(Batch.objects.exists())
        self.upload(file, "commit", 201, sheet="Первый", **confirmed)
        self.assertEqual(Batch.objects.get().intake_code, "X-02")

    def test_xlsx_from_template_links_catalog_sample_and_preserves_leading_zeros(self):
        template = self.client.get(reverse("natcenter_template"))
        book = load_workbook(BytesIO(template.content))
        book.active.append(["NC №1", "Пшеница", "0007", "Сорт А", "Заметка"])
        book.active.append(["0002", "Ячмень", "0007"])
        file = as_xlsx(book)
        token = self.upload(file)["token"]
        self.assertEqual(self.upload(file, "commit", 201, token=token)["created"], 2)
        self.assertEqual(Batch.objects.get(sample=self.sample).notes, "Заметка")
        second = Batch.objects.get(intake_code="0002")
        self.assertEqual((second.registered_by, second.accession), (self.member, self.secondary))
        self.assertFalse(Batch.objects.filter(extracted_on__isnull=False).exists())

    def test_commit_revalidates_preview_and_pages_preserve_counts(self):
        file = as_csv("Код;Культура;ВИР\n" + "".join(f"{i:03d};Пшеница;0007\n" for i in range(26)))
        preview = self.upload(file)
        self.assertEqual(preview["valid"], 26)
        self.assertFalse(Batch.objects.exists())
        self.assertEqual(self.upload(file, "commit", 201, token=preview["token"])["created"], 26)
        self.upload(file, "commit", 409, token=preview["token"])
        page = self.board(page=2)
        self.assertEqual((page["total"], page["pages"], len(page["rows"])), (26, 2, 1))
        self.assertEqual(page["counts"]["measurement"], 26)

    def test_journal_reuses_totals_and_prefetches_people_once_per_page(self):
        batches = Batch.objects.bulk_create([
            Batch(crop=self.primary.crop, intake_code=f"Код-{i}", registered_by=self.member,
                  accession=self.primary, extracted_on=None)
            for i in range(26)
        ])
        for batch in batches:
            event = Event.objects.create(batch=batch, actor=self.lead, stage="germination", status="done")
            event.teammates.add(self.member, self.other)
        # У последней карточки другая культура и тот же номер в каталоге.
        Batch.objects.create(crop=self.secondary.crop, intake_code="Другая", accession=self.secondary,
                             extracted_on=None)
        self.client.force_login(self.lead)
        for page, size in [(1, 25), (2, 1)]:
            # Сессия, пользователь, роль, сводка, страница, события, коллеги, наличие справочника.
            with self.assertNumQueries(8) as queries:
                data = self.board(q="ПШЕНИЦА", filter="unfinished", page=page)
            self.assertEqual((data["page"], data["pages"], len(data["rows"])), (page, 2, size))
            self.assertEqual(data["total"], 26)
            self.assertEqual(data["counts"]["unfinished"], data["total"])
            self.assertEqual(data["counts"]["germination"], 0)
            self.assertEqual(data["rows"][0]["registered_by"], self.member.username)
            self.assertEqual(data["rows"][0]["marks"]["germination"]["team_ids"],
                             sorted([self.member.pk, self.other.pk]))
            counts = [query["sql"] for query in queries if "COUNT(" in query["sql"]]
            self.assertEqual(len(counts), 1)
            self.assertEqual(counts[0].count("SELECT"), 1)
        with self.assertNumQueries(5):
            empty = self.board(filter="complete")
        self.assertEqual((empty["page"], empty["pages"], empty["total"], empty["rows"]), (1, 1, 0, []))
        self.assertEqual(empty["counts"]["all"], 27)

    def test_current_marks_override_legacy_columns_and_multiple_failures_count_once(self):
        batch = Batch.objects.create(sample=self.sample, crop="Тест", extracted_by=self.lead, concentration_ng_ul=0)
        for stage, status in [("extraction", "pending"), ("measurement", "failed"), ("fixation", "failed")]:
            Event.objects.create(batch=batch, actor=self.member, stage=stage, status=status)
        Event.objects.create(batch=batch, actor=self.member, stage="extraction", status="done", current=False)
        data = self.board(q="nc №1", filter="failed")
        self.assertEqual(data["total"], 1)
        self.assertEqual(data["counts"], dict(all=1, complete=0, failed=1, unfinished=1, germination=1,
                                              fixation=1, extraction=1, measurement=1, unverified=1))
        self.assertEqual(data["rows"][0]["marks"]["measurement"]["status"], "failed")
        self.assertEqual(data["rows"][0]["marks"]["extraction"]["status"], "pending")
        self.assertEqual(self.board(filter="extraction")["total"], 1)


@skipUnlessDBFeature("has_select_for_update")
class ConcurrentMarksTests(TransactionTestCase):
    def test_only_one_parallel_write_on_the_same_version(self):
        users = [get_user_model().objects.create_user(name, is_staff=True) for name in ("first", "second")]
        entry = Accession.objects.create(
            crop="C", crop_key="c", catalog_number="001", variety="Тест", created_by=users[0],
        )
        batch = Batch.objects.create(
            intake_code="X", intake_key="x", crop="C", extracted_on=None, accession=entry,
            verified_by=users[0], verified_at=timezone.now(),
        )
        barrier = Barrier(2)

        def post(user):
            try:
                client = Client()
                client.force_login(user)
                barrier.wait(timeout=10)
                return client.post(reverse("natcenter_stage"), {
                    "id": batch.pk, "revision": 0, "stage": "fixation", "status": "done",
                    "catalog_number": batch.accession.catalog_number,
                }, content_type="application/json").status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertCountEqual(pool.map(post, users), [200, 409])
        self.assertEqual(Event.objects.filter(batch=batch).count(), 1)
