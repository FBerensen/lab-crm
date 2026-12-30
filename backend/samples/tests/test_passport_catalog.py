from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from lab.models import (
    MaterialPassport, NatCenterAccession, NatCenterBatch, Project, Sample, SourceBlock, SourceBlockWell, Task,
)
from samples.access import LIMITED


class CatalogTests(TestCase):
    root = "/api/passports/"

    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        cls.manager = users.create_user("manager", is_staff=True)
        cls.writer = users.create_user("writer", is_staff=True)
        cls.reader = users.create_user("reader", is_staff=True)
        cls.manager.groups.add(Group.objects.get_or_create(name="Руководители")[0])
        cls.writer.groups.add(Group.objects.get_or_create(name="Исполнители")[0])
        cls.limited = Group.objects.get_or_create(name=LIMITED)[0]
        cls.project = Project.objects.create(title="Архив", kind="Проект", manager=cls.manager)
        cls.samples = []
        for n, crop in enumerate(["Горох", "Горох", "Овёс"], 1):
            material = MaterialPassport.objects.create(vir_catalogue_number="К-007", species=crop)
            cls.samples.append(Sample.objects.create(
                series="АБ", number=str(n), kind="Другое", project=cls.project, material_passport=material,
            ))
        cls.one, cls.two, cls.other = cls.samples
        cls.task = Task.objects.create(title="Проверка", owner=cls.writer, reviewer=cls.manager,
                                       project=cls.project, sample=cls.one, due=timezone.localdate())
        cls.task.samples.add(cls.one, cls.two)
        cls.another = Task.objects.create(title="Архивация", owner=cls.reader, reviewer=cls.manager,
                                          project=cls.project, sample=cls.one, due=timezone.localdate())
        cls.block = SourceBlock.objects.create(name="Планшет", default_dna_ul=1, default_water_ul=1,
                                               created_by=cls.manager, updated_by=cls.manager)
        for n, sample in enumerate([cls.one, cls.two], 1):
            SourceBlockWell.objects.create(block=cls.block, sample=sample, row="A", column=n, dna_ul=1, water_ul=1,
                                           created_by=cls.manager, updated_by=cls.manager)

    def setUp(self):
        self.client.force_login(self.writer)
        self.detail = f"{self.root}sample/{self.one.pk}/"

    def get(self, **params):
        response = self.client.get(self.root, {"filters": "1", **params})
        self.assertEqual(response.status_code, 200, response.content[:200])
        return response.json()

    def post(self, url, data):
        return self.client.post(url, data, content_type="application/json")

    def test_exact_number_and_tasks_do_not_duplicate_samples_or_wells(self):
        self.assertEqual(self.get(vir="К-007")["total"], 3)
        data = self.get(crop="Горох", vir="К-007", owner=self.writer.pk, task=self.task.pk)
        self.assertEqual(data["total"], 2)
        self.assertEqual(data["filters"]["numbers"], [{"vir": "К-007", "total": 2}])
        self.assertEqual([len(s["tasks"]) for s in data["rows"]], [1, 1])
        self.assertEqual(self.get(owner=self.writer.pk, task=self.another.pk)["total"], 0)
        self.assertEqual(self.get(crop="Горох", vir="K-007")["total"], 0)
        self.assertEqual(self.get(mine="1")["total"], 2)
        self.assertEqual(self.get(section="blocks", task=self.task.pk)["rows"][0]["filled"], 2)
        self.assertEqual(self.get(section="blocks", crop="Овёс")["total"], 0)
        self.assertEqual(self.client.get(self.root, {"owner": "-1"}).status_code, 400)

    def test_restrictions_apply_to_links_files_edits_and_filter_options(self):
        self.writer.groups.add(self.limited)
        data = self.get(mine="0")
        self.assertTrue(data["restricted"])
        self.assertEqual(data["total"], 2)
        self.assertEqual(data["filters"]["crops"], [{"crop": "Горох", "total": 2}])
        hidden = f"{self.root}sample/{self.other.pk}/"
        for path in ["", "history/", "records/", "records/1/file/", "expenses/", "custody/"]:
            self.assertEqual(self.client.get(hidden + path).status_code, 404, path)
        for path in ["preparation/", "project/", "records/review/", "expenses/", "custody/"]:
            self.assertEqual(self.post(hidden + path, {}).status_code, 404, path)
        for model in ["sample", "materialpassport", "sourceblock"]:
            self.assertEqual(self.client.get(reverse(f"admin:lab_{model}_changelist")).status_code, 403)
        self.assertEqual(self.client.get(self.detail).status_code, 200)
        create = {"projects": [self.project.pk], "series": "АБ", "number": "10", "kind": "Другое",
                  "sample_type": "bulk"}
        self.assertEqual(self.post(self.root + "enroll/", {**create, "parent": self.other.pk}).status_code, 400)
        own = self.post(self.root + "enroll/", create)
        self.assertEqual(own.status_code, 201, own.content)
        self.assertEqual(self.get()["total"], 3)
        self.writer.user_permissions.add(Permission.objects.get(codename="view_all_passports"))
        self.assertEqual(self.get()["total"], 4)
        self.manager.groups.add(self.limited)
        self.client.force_login(self.manager)
        self.assertFalse(self.get()["restricted"])

    def test_preparation_facts_are_per_sample_revisioned_and_audited(self):
        url = self.detail + "preparation/"
        payload = {"revision": 0, "sample_type": "genotype", "solvent": "Вариант А",
                   "extracted_on": timezone.localdate().isoformat(), "extraction_method": "Учётная запись",
                   "rnase": False}
        future = (timezone.localdate() + timedelta(days=1)).isoformat()
        for bad in [{"sample_type": "other"}, {"rnase": 1}, {"extracted_on": future}, {"solvent": "x"*161}]:
            self.assertEqual(self.post(url, {**payload, **bad}).status_code, 400, bad)
        saved = self.post(url, payload)
        self.assertEqual(saved.status_code, 200, saved.content)
        self.assertEqual(self.post(url, payload).status_code, 409)
        info = self.client.get(self.detail).json()["preparation"]
        self.assertEqual(info, saved.json())
        self.assertIs(info["rnase"], False)
        self.assertEqual(info["updated_by"], "writer")
        self.assertEqual(info["revision"], 1)
        self.assertIn("Данные пробы", str(self.client.get(self.detail + "history/").json()))
        second = self.client.get(f"{self.root}sample/{self.two.pk}/").json()["preparation"]
        self.assertIsNone(second["rnase"])
        self.assertFalse(second["sample_type"])
        self.client.force_login(self.reader)
        self.assertEqual(self.post(url, {**payload, "revision": 1}).status_code, 403)

    def test_inbox_and_block_visibility_follow_the_same_scope(self):
        accession = NatCenterAccession.objects.create(crop="Горох", crop_key="горох", catalog_number="К-007",
                                                       variety="Тест", created_by=self.manager)
        batch = NatCenterBatch.objects.create(
            intake_code="REG-01", intake_key="reg-01", crop="Горох", accession=accession, extracted_on=None,
            registered_by=self.writer,
        )
        self.writer.groups.add(self.limited)
        self.assertEqual(self.get(section="inbox")["filters"]["numbers"], [{"vir": "К-007", "total": 1}])
        self.assertEqual(self.get(section="blocks")["total"], 1)
        self.reader.groups.add(self.limited)
        self.another.delete()
        self.client.force_login(self.reader)
        self.assertEqual(self.get(section="inbox")["total"], 0)
        self.assertEqual(self.get(section="blocks")["total"], 0)
        self.assertEqual(self.client.get(f"{self.root}batch/{batch.pk}/").status_code, 404)
