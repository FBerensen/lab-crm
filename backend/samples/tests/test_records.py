from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from lab.models import Audit, Project, Sample, SampleRecord


class SampleRecordTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        cls.author = users.create_user("author", is_staff=True)
        cls.viewer = users.create_user("viewer", is_staff=True)
        cls.manager = users.create_user("manager", is_staff=True)
        cls.manager.groups.add(Group.objects.get_or_create(name="Руководители")[0])
        cls.member = users.create_user("member")
        cls.member.groups.add(Group.objects.get_or_create(name="Наццентр")[0])
        project = Project.objects.create(title="Архив", kind="Проект", manager=cls.manager)
        cls.first, cls.second = [
            Sample.objects.create(series="ТТ", number=str(i), project=project, kind="Коллекционный образец")
            for i in [1, 2]
        ]
        cls.url = reverse("sample_records", args=[cls.first.pk])
        cls.approval = reverse("sample_record_review", args=[cls.first.pk])

    def setUp(self):
        media = TemporaryDirectory()
        self.addCleanup(media.cleanup)
        self.root = Path(media.name)
        self.enterContext(self.settings(MEDIA_ROOT=media.name))
        self.client.force_login(self.author)

    def upload(self, **fields):
        return self.client.post(self.url, {"text": "Первая запись", **fields})

    def review(self, pk, **fields):
        return self.client.post(self.approval, {"id": pk, "action": "approve", **fields}, content_type="application/json")

    def test_file_follows_visibility_and_sample_scope(self):
        payload = b"%PDF-1.6\n%%EOF"
        uploaded = SimpleUploadedFile("Справка.pdf", payload)
        response = self.upload(file=uploaded, state="current", author=self.viewer.pk, sample=self.second.pk)
        self.assertEqual(response.status_code, 201)
        record = SampleRecord.objects.get()
        self.assertEqual(record.state, "pending")
        self.assertEqual(record.author, self.author)
        self.assertEqual(record.sample, self.first)
        listing = self.client.get(self.url)
        self.assertIn("no-store", listing["Cache-Control"])
        row = listing.json()["rows"][0]
        self.assertEqual(row["filename"], "Справка.pdf")
        self.assertNotIn(record.file.name, str(row))
        self.assertEqual(self.client.get(reverse("sample_record_download", args=[self.second.pk, record.pk])).status_code, 404)
        self.client.force_login(self.viewer)
        self.assertEqual(self.client.get(self.url).json()["rows"], [])
        self.assertEqual(self.client.get(row["download"]).status_code, 404)
        self.client.force_login(self.manager)
        self.assertEqual(self.review(record.pk).status_code, 200)
        self.client.force_login(self.viewer)
        self.assertEqual(self.client.get(self.url).json()["current"]["id"], record.pk)
        response = self.client.get(row["download"])
        self.assertIn("no-store", response["Cache-Control"])
        self.assertIn("attachment", response["Content-Disposition"])
        self.assertEqual(b"".join(response.streaming_content), payload)
        record.file.delete(save=False)
        self.assertEqual(self.client.get(row["download"]).status_code, 404)

    def test_only_one_current_and_stale_review_does_not_replace_it(self):
        first = self.upload().json()["id"]
        second = self.upload(text="Исправленный вариант").json()["id"]
        self.assertEqual(self.review(first).status_code, 403)
        self.client.force_login(self.manager)
        self.assertEqual(self.review(first).status_code, 200)
        self.assertEqual(self.review(first).status_code, 409)
        self.assertEqual(self.review(second).status_code, 409)
        self.assertEqual(self.review(second, current=first + 1).status_code, 409)
        self.assertEqual(self.client.get(self.url).json()["current"]["id"], first)
        self.assertEqual(self.review(second, current=first).status_code, 200)
        listing = self.client.get(self.url).json()
        self.assertEqual(listing["current"]["id"], second)
        self.assertEqual(listing["current"]["reviewer"], "manager")
        self.assertEqual(listing["rows"][0]["state"], "archived")
        self.assertEqual(listing["rows"][0]["text"], "Первая запись")
        self.assertEqual(Audit.objects.filter(entity="lab.SampleRecord").count(), 5)
        with self.assertRaises(IntegrityError), transaction.atomic():
            SampleRecord.objects.filter(pk=first).update(state="current")
        self.client.force_login(self.viewer)
        self.assertEqual(self.client.get(self.url).json()["total"], 0)

    def test_return_requires_a_reason_and_preserves_history(self):
        pk = self.upload().json()["id"]
        self.client.force_login(self.manager)
        self.assertEqual(self.review(pk, action="return", comment=" ").status_code, 400)
        self.assertEqual(self.review(pk, action="return", comment="Проверьте номер.").status_code, 200)
        self.assertEqual(self.review(pk).status_code, 409)
        self.client.force_login(self.author)
        row = self.client.get(self.url).json()["rows"][0]
        self.assertEqual((row["state"], row["comment"]), ("returned", "Проверьте номер."))
        self.client.force_login(self.viewer)
        self.assertEqual(self.client.get(self.url).json()["rows"], [])

    def test_staff_and_csrf_required(self):
        pk = self.upload().json()["id"]
        self.client.logout()
        self.assertEqual(self.client.get(self.url).status_code, 401)
        self.client.force_login(self.member)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertEqual(self.upload().status_code, 403)
        self.assertEqual(self.review(pk).status_code, 403)
        browser = Client(enforce_csrf_checks=True)
        browser.force_login(self.manager)
        self.assertEqual(browser.post(self.url, {"text": "Текст"}).status_code, 403)
        self.assertEqual(browser.post(self.approval, {}, content_type="application/json").status_code, 403)

    def test_invalid_uploads_and_storage_rollback(self):
        self.assertEqual(self.upload(text=" ").status_code, 400)
        self.assertEqual(self.upload(text="-" * 4001).status_code, 400)
        self.assertEqual(self.upload(file=SimpleUploadedFile("bad.pdf", b"wrong")).status_code, 400)
        self.assertEqual(self.upload(file=SimpleUploadedFile("bad.exe", b"%PDF-")).status_code, 400)
        with patch("samples.records.audit", side_effect=OSError()), self.assertLogs("samples.records"):
            self.assertEqual(self.upload(file=SimpleUploadedFile("ok.pdf", b"%PDF-test")).status_code, 500)
        self.assertFalse(any(path.is_file() for path in self.root.rglob("*")))
        self.assertFalse(SampleRecord.objects.exists())

    def test_current_stays_visible_on_each_page_of_other_versions(self):
        current = SampleRecord.objects.create(
            sample=self.first, text="Итог", state="current", reviewer=self.manager,
            reviewed_at=timezone.now(), author=self.author,
        )
        SampleRecord.objects.bulk_create(
            [SampleRecord(sample=self.first, text=str(i), author=self.author) for i in range(10)]
        )
        listing = self.client.get(self.url, {"page": 2}).json()
        self.assertEqual(listing["current"]["id"], current.pk)
        self.assertEqual(listing["total"], 10)
        self.assertEqual(len(listing["rows"]), 2)
