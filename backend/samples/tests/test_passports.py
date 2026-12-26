from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase
from django.utils import timezone

from lab.models import (
    Audit, MaterialPassport, NatCenterAccession, NatCenterBatch, NatCenterStageEvent, Project, Sample,
    SampleCustody, SampleRecord, Task, WorkLog,
)


class PassportTests(TestCase):
    base = "/api/passports/"

    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        cls.manager = users.create_user("manager", is_staff=True)
        cls.writer = users.create_user("writer", is_staff=True)
        cls.staff = users.create_user("staff", is_staff=True)
        cls.member = users.create_user("member")
        for group, person in [("Руководители", cls.manager), ("Исполнители", cls.writer), ("Наццентр", cls.member)]:
            person.groups.add(Group.objects.get_or_create(name=group)[0])
        cls.project = Project.objects.create(title="Архив", kind="Проект", manager=cls.manager)
        cls.material = MaterialPassport.objects.create(vir_catalogue_number="К-007", species="Горох")
        cls.sample = Sample.objects.create(series="НЦ", number="1", kind="Другое", project=cls.project,
                                           material_passport=cls.material)
        cls.entry = NatCenterAccession.objects.create(crop="Горох", crop_key="горох", catalog_number="К-007",
                                                      variety="Учебный", created_by=cls.manager)
        cls.batch = NatCenterBatch.objects.create(
            intake_code="REG-01", intake_key="reg-01", crop="Горох", accession=cls.entry, extracted_on=None,
            registered_by=cls.member,
        )

    def setUp(self):
        self.client.force_login(self.manager)
        self.detail = f"sample/{self.sample.pk}/"
        self.form = {"series": "АБ", "number": "2", "projects": [self.project.pk], "kind": "Другое"}
        self.registration = {"crop": "Горох", "vir": "К-007", "batch": self.batch.pk, "revision": 0}
        self.link = {**self.registration, "sample": self.sample.pk, "code": self.sample.code}

    def post(self, payload, path="enroll/"):
        return self.client.post(self.base + path, payload, content_type="application/json")

    def get(self, path="", **query):
        response = self.client.get(self.base + path, query)
        self.assertEqual(response.status_code, 200, response.content[:200])
        self.assertIn("no-store", response.headers["Cache-Control"])
        return response.json()

    def test_staff_boundary_and_missing_objects(self):
        for who, status in [(None, 401), (self.member, 403)]:
            self.client.logout()
            if who:
                self.client.force_login(who)
            for path in ["", "options/", self.detail, self.detail + "history/", f"batch/{self.batch.pk}/"]:
                self.assertEqual(self.client.get(self.base + path).status_code, status)
            self.assertEqual(self.post(self.form).status_code, status)
        self.client.force_login(self.staff)
        self.assertFalse(self.get()["can_create"])
        self.assertEqual(self.post(self.form).status_code, 403)
        self.assertEqual(self.client.get(self.base + "sample/999999/").status_code, 404)
        self.client.force_login(self.writer)
        self.assertEqual(self.post(self.link).status_code, 403)
        self.assertEqual(self.post(self.form).status_code, 201)

    def test_filter_and_pagination_keep_a_fixed_query_budget(self):
        for i in range(2, 29):
            Sample.objects.create(series="НЦ", number=str(i), project=self.project, kind="Другое")
        self.assertEqual(self.post(self.link).status_code, 200)
        for page in [1, 2]:
            with self.assertNumQueries(7):
                data = self.get(page=page)
            self.assertEqual(data["total"], 28)
            self.assertEqual(len(data["rows"]), 25 if page == 1 else 3)
        for field in ("горОх", "нц №1", "АРХИВ", "учебный", "reg-01"):
            row, = self.get(q=field, vir="К-007")["rows"]
            self.assertEqual(row["id"], self.sample.pk)
        for wrong in ("К-7", "K-007", "к-007"):
            self.assertEqual(self.get(vir=wrong)["total"], 0)

    def test_derived_sample_inherits_identity_and_cannot_lose_common_project(self):
        other = self.post({"title": "Проект 2", "kind": "Проект"}, "options/").json()["id"]
        payload = {**self.form, "parent": self.sample.pk}
        self.assertEqual(self.post({**payload, "projects": [other]}).status_code, 400)
        self.assertTrue(self.post({"project": other}, self.detail + "project/").json()["changed"])
        self.assertFalse(self.post({"project": other}, self.detail + "project/").json()["changed"])
        child = self.post(payload).json()["id"]
        self.assertEqual(Sample.objects.get(pk=child).material_passport, self.material)
        self.assertEqual(self.get(self.detail)["children"]["rows"][0]["id"], child)
        self.assertEqual(self.get(f"sample/{child}/")["parent"]["code"], self.sample.code)

    def test_bad_dates_duplicate_and_invalid_number_roll_back_material(self):
        for changes in ({"number": "999"}, {"number": "1", "series": "НЦ"}, {"vir": "К-7"},
                        {"sampling_date": "2022-05-01", "received": "2022-03-01"}, {"projects": [True]}):
            response = self.post({**self.form, "crop": "Горох", "vir": "К-007", **changes})
            self.assertEqual(response.status_code, 400, response.content)
        self.assertEqual(MaterialPassport.objects.count(), 1)
        self.assertEqual(Sample.objects.count(), 1)

    def test_enrollment_from_batch_is_atomic_and_does_not_change_other_records(self):
        self.assertEqual(self.get(section="inbox")["total"], 1)
        data = self.post({**self.form, **self.registration}).json()
        self.assertEqual(self.get(section="inbox")["total"], 0)
        self.assertEqual(self.get(section="samples", scope="linked")["rows"][0]["id"], data["id"])
        self.assertEqual(self.get(f"sample/{data['id']}/")["batches"][0]["id"], self.batch.pk)
        self.assertEqual(self.post(self.link).status_code, 409)
        self.assertEqual(self.post({**self.form, **self.registration, "number": "3"}).status_code, 409)
        self.assertEqual(Sample.objects.count(), 2)
        self.assertTrue(Audit.objects.filter(object_id=str(data["id"]), actor=self.manager).exists())

    def test_candidates_require_explicit_code_exact_catalog_and_revision(self):
        row, = self.get(f"batch/{self.batch.pk}/candidates/")["rows"]
        self.assertEqual(row["code"], self.sample.code)
        for change in ({"code": "НЦ №2"}, {"vir": "K-007"}, {"revision": 1}, {"crop": "Другая"}):
            self.assertEqual(self.post({**self.link, **change}).status_code, 409)
        self.material.species = "Другая"
        self.material.save()
        self.assertEqual(self.post(self.link).status_code, 400)
        self.material.species = "Горох"
        self.material.vir_catalogue_number = "К-7"
        self.material.save()
        self.assertEqual(self.post(self.link).status_code, 409)
        self.assertEqual(self.client.post("/api/natcenter/samples/", {
            "code": self.sample.code, "crop": "Горох", "catalog_number": "К-007",
        }, content_type="application/json").status_code, 400)
        self.batch.refresh_from_db()
        self.assertIsNone(self.batch.sample_id)

    def test_timeline_has_authors_teams_and_no_hidden_record_metadata(self):
        self.assertEqual(self.post(self.link).status_code, 200)
        item = NatCenterStageEvent.objects.create(
            batch=self.batch, stage="germination", status="done", worked_on=timezone.localdate(),
            actor=self.manager, actor_participated=False,
        )
        item.teammates.add(self.member, self.writer)
        SampleCustody.objects.create(sample=self.sample, actor=self.manager, revision=1, action="move", target_name="Б")
        SampleRecord.objects.create(sample=self.sample, author=self.writer, text="Промежуточный текст", original_name="архив.pdf")
        task = Task.objects.create(title="Задача", owner=self.manager, reviewer=self.staff,
                                   project=self.project, sample=self.sample, due=timezone.localdate())
        task.samples.add(self.sample)
        log = WorkLog.objects.create(actor=self.manager, operation="Учёт", detail="Принято")
        log.samples.add(self.sample)
        self.assertEqual(self.get(self.detail)["tasks"]["total"], 1)
        self.assertEqual(self.get(self.detail + "history/")["total"], 6)
        self.client.force_login(self.staff)
        history = self.get(self.detail + "history/")
        self.assertEqual(history["total"], 5)
        self.assertNotIn("архив.pdf", str(history))
        rows = {r["source"]: r for r in history["rows"]}
        self.assertEqual(rows["center"]["people"], ["member", "writer"])
        self.assertEqual(rows["center"]["actor"], "manager")
        self.assertEqual(rows["log"]["message"], "Принято")
        self.assertEqual(rows["storage"]["message"], "Б")
        self.assertEqual(rows["passport"]["message"], self.batch.intake_code)

    def test_timeline_pages_have_no_repeated_items(self):
        SampleCustody.objects.bulk_create([
            SampleCustody(sample=self.sample, actor=self.manager, revision=i, action="move", target_name="Б")
            for i in range(1, 26)
        ])
        first = self.get(self.detail + "history/")
        second = self.get(self.detail + "history/", page=2)
        self.assertEqual((len(first["rows"]), len(second["rows"])), (20, 5))
        self.assertEqual(len({r["id"] for r in first["rows"] + second["rows"]}), 25)
