from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.db import connection
from django.test import TestCase
from django.urls import reverse

from lab.models import Project, Sample, SourceBlock, StoragePlace
from .models import NatCenterAliquot, NatCenterBatch


class NatCenterTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        cls.owner = users.create_user("owner", is_staff=True)
        cls.other = users.create_user("other", is_staff=True)
        cls.head = users.create_user("head", is_staff=True)
        cls.head.groups.add(Group.objects.get_or_create(name="Руководители")[0])
        project = Project.objects.create(title="Учёт", kind="Проект", manager=cls.head)
        cls.sample = Sample.objects.create(series="NC", number="1", kind="Другое", project=project)
        cls.place = StoragePlace.objects.create(name="Архив тестов")
        cls.block = SourceBlock.objects.create(
            name="Блок тестов", created_by=cls.owner, updated_by=cls.owner,
            default_dna_ul=0, default_water_ul=0, storage_place=cls.place,
        )

    def setUp(self):
        self.client.force_login(self.owner)


class NatCenterAdminTests(NatCenterTestCase):
    def setUp(self):
        super().setUp()
        self.add = reverse("admin:lab_natcenterbatch_add")
        self.data = {
            "crop": "Тест", "sample": self.sample.pk, "extraction_method": "Тест",
            "extracted_on": "2030-01-15", "qc_status": "pending", "extracted_by": self.other.pk,
            "aliquots-TOTAL_FORMS": 1, "aliquots-INITIAL_FORMS": 0,
            "aliquots-0-label": "Экземпляр 1", "aliquots-0-volume_ul": "1.00",
            "aliquots-0-storage_place": self.place.pk, "aliquots-0-source_block": self.block.pk,
            "aliquots-0-well_position": "A1",
        }

    def create_record(self):
        self.assertEqual(self.client.post(self.add, self.data).status_code, 302)
        batch = NatCenterBatch.objects.get()
        item = batch.aliquots.get()
        self.data.update({
            "aliquots-INITIAL_FORMS": 1, "aliquots-0-id": item.pk, "aliquots-0-batch": batch.pk,
            "aliquots-0-well_position": "A2", "notes": "Изменение",
        })
        return reverse("admin:lab_natcenterbatch_change", args=[batch.pk])

    def test_staff_creates_and_edits_own_record_with_storage(self):
        self.assertContains(self.client.get(self.add), 'name="aliquots-0-label"')
        change = self.create_record()
        self.assertEqual(NatCenterBatch.objects.get().extracted_by, self.owner)
        item = NatCenterAliquot.objects.get()
        self.assertEqual(item.storage_place, self.place)
        self.assertEqual(item.source_block, self.block)
        self.assertEqual(item.well_position, "A1")
        self.assertEqual(self.client.post(change, self.data).status_code, 302)
        self.assertEqual(NatCenterBatch.objects.get().extracted_by, self.owner)
        self.assertEqual(NatCenterAliquot.objects.get().well_position, "A2")

    def test_other_staff_can_view_but_not_edit(self):
        change = self.create_record()
        self.client.force_login(self.other)
        response = self.client.get(change)
        self.assertContains(response, "Экземпляр 1")
        self.assertNotContains(response, 'name="aliquots-0-label"')
        self.assertEqual(self.client.post(change, self.data).status_code, 403)
        self.assertEqual(NatCenterBatch.objects.get().notes, "")
        self.assertEqual(NatCenterAliquot.objects.get().well_position, "A1")

    def test_lead_can_edit_storage_without_reassigning_author(self):
        change = self.create_record()
        self.client.force_login(self.head)
        self.assertEqual(self.client.post(change, self.data).status_code, 302)
        batch = NatCenterBatch.objects.get()
        self.assertEqual(batch.notes, "Изменение")
        self.assertEqual(batch.extracted_by, self.owner)
        self.assertEqual(batch.aliquots.get().well_position, "A2")

    def test_invalid_storage_row_does_not_create_partial_record(self):
        self.data["aliquots-0-volume_ul"] = ""
        response = self.client.post(self.add, self.data)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(NatCenterBatch.objects.exists())


class NatCenterApiTests(NatCenterTestCase):
    def records(self, **params):
        response = self.client.get(reverse("api_natcenter"), params)
        self.assertEqual(response.status_code, 200)
        return response.json()

    def test_search_uses_literal_text_and_returns_all_storage_rows_once(self):
        batch = NatCenterBatch.objects.create(
            sample=self.sample, extracted_by=self.owner, crop="Пшеница",
            extraction_method="Тест [1]", concentration_ng_ul=0,
        )
        for position in ("A1", "A2"):
            NatCenterAliquot.objects.create(
                batch=batch, label="Архивная копия", volume_ul=1, storage_place=self.place,
                source_block=self.block, well_position=position,
            )
        queries = [
            " Пшеница ", "nc №1", "[1]", "OWNER", "Архивная копия",
            "Архив тестов", "Блок тестов", "a1",
        ]
        if connection.vendor == "sqlite":
            queries.append("пшеница")
        for query in queries:
            with self.subTest(q=query):
                result = self.records(q=query)
                self.assertEqual(result["total"], 1)
                row = result["batches"][0]
                self.assertEqual(row["concentration_ng_ul"], "0.00")
                self.assertEqual([a["well_position"] for a in row["aliquots"]], ["A1", "A2"])
        self.assertEqual(self.records(q=".*")["total"], 0)

    def test_filters_apply_before_pagination(self):
        for index in range(28):
            NatCenterBatch.objects.create(
                sample=self.sample, extracted_by=self.owner,
                crop="Тест" if index < 27 else "Другое",
                qc_status="passed" if index == 26 else "pending",
            )
        first = self.records(q="Тест", status="pending", page=1)
        self.assertEqual((first["total"], first["page"], first["pages"]), (26, 1, 2))
        self.assertEqual(len(first["batches"]), 25)
        self.assertIn({"value": "pending", "label": NatCenterBatch.QCStatus.PENDING.label}, first["statuses"])
        second = self.records(q="Тест", status="pending", page=2)
        self.assertEqual(len(second["batches"]), 1)
        ids = [row["id"] for row in first["batches"] + second["batches"]]
        self.assertEqual(len(set(ids)), 26)
        self.assertEqual(ids, sorted(ids, reverse=True))
