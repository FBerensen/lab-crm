from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase
from django.urls import reverse

from lab.models import Audit, MarkerDocument


class DocumentRegistryTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.author = User.objects.create_user("author", is_staff=True)
        cls.colleague = User.objects.create_user("observer", is_staff=True)
        cls.lead = User.objects.create_user("reviewer", is_staff=True)
        cls.lead.groups.add(Group.objects.get_or_create(name="Руководители")[0])
        cls.url = reverse("marker_documents")

    def setUp(self):
        media = TemporaryDirectory()
        self.addCleanup(media.cleanup)
        self.root = Path(media.name)
        override = self.settings(MEDIA_ROOT=media.name)
        override.enable()
        self.addCleanup(override.disable)
        self.client.force_login(self.author)

    def upload(self, version="1", **overrides):
        return self.client.post(self.url, {
            "marker": " mr-01 ", "title": "Карточка", "kind": "pcr",
            "paper_ref": "Ж-15", "version": version,
            "author": self.colleague.pk, "state": "current",
            "file": SimpleUploadedFile("Копия.pdf", b"%PDF-1.6\n%%EOF"),
            **overrides,
        })

    def review(self, pk, action="approve"):
        return self.client.post(reverse("marker_review"), {"id": pk, "action": action},
                                content_type="application/json")

    def test_private_draft_and_unchanged_download(self):
        self.assertEqual(self.upload().status_code, 201)
        doc = MarkerDocument.objects.get()
        self.assertEqual(doc.author, self.author)
        self.assertEqual(doc.state, "draft")
        self.assertEqual(doc.marker, "MR-01")
        self.assertIsNone(doc.reviewer)
        self.assertTrue(doc.file.name.startswith(f"documents/{self.author.pk}/"))
        result = self.client.get(self.url, {"state": "draft"}).json()["documents"][0]
        self.assertEqual(result["paper_ref"], "Ж-15")
        self.assertNotIn(doc.file.name, str(result))
        response = self.client.get(result["download"])
        self.assertIn("attachment", response["Content-Disposition"])
        self.assertEqual(b"".join(response.streaming_content), b"%PDF-1.6\n%%EOF")
        self.client.force_login(self.colleague)
        self.assertEqual(self.client.get(result["download"]).status_code, 404)
        self.assertEqual(self.client.get(self.url, {"state": ""}).json()["total"], 0)

    def test_only_lead_can_confirm_and_old_version_is_kept(self):
        first = self.upload().json()["id"]
        second = self.upload("2").json()["id"]
        other = self.upload(kind="restriction").json()["id"]
        self.assertEqual(self.review(first).status_code, 403)
        self.client.force_login(self.lead)
        for pk in [first, other, second]:
            self.assertEqual(self.review(pk).status_code, 200)
        self.assertEqual(self.review(first).status_code, 409)
        self.assertEqual(MarkerDocument.objects.get(pk=first).state, "archived")
        self.assertEqual(self.client.get(self.url, {"state": "archived"}).json()["total"], 1)
        self.client.force_login(self.colleague)
        current = self.client.get(self.url, {"marker": "mr-01"}).json()["documents"]
        self.assertCountEqual([row["id"] for row in current], [second, other])
        self.assertTrue(all(row["reviewer"] == "reviewer" and row["reviewed_at"] for row in current))
        self.assertEqual(Audit.objects.filter(entity="lab.MarkerDocument").count(), 7)
        self.client.force_login(self.lead)
        self.assertEqual(self.review(second, "archive").status_code, 200)
        self.assertEqual(self.client.get(self.url, {"kind": "pcr"}).json()["total"], 0)

    def test_catalogue_is_scoped_to_kind_and_crop_and_only_shows_current(self):
        first = self.upload(crop="  ГОРОХ ").json()["id"]
        other = self.upload(crop="Ячмень").json()["id"]
        second = self.upload("2", crop="Горох").json()["id"]
        self.upload(crop="Овёс")
        self.client.force_login(self.lead)
        for pk in [first, other, second]:
            self.assertEqual(self.review(pk).status_code, 200)
        params = {"catalogue": 1, "kind": "pcr"}
        self.assertEqual(self.client.get(self.url, params).json()["crops"], ["Горох", "Ячмень"])
        self.assertEqual(self.client.get(self.url, {**params, "kind": "restriction"}).json()["crops"], [])
        self.client.force_login(self.colleague)
        for crop, pk in [("Горох", second), ("Ячмень", other)]:
            params["crop"] = crop
            self.assertEqual(self.client.get(self.url, params).json()["markers"], ["MR-01"])
            doc = self.client.get(self.url, {**params, "marker": "MR-01"}).json()["document"]
            self.assertEqual(doc["id"], pk)
            self.assertEqual(self.client.get(self.url, {"crop": crop}).json()["total"], 1)

    def test_duplicate_and_invalid_file_do_not_overwrite(self):
        self.assertEqual(self.upload().status_code, 201)
        self.assertIn(self.upload(marker="MR-01").status_code, (400, 409))
        for name in ("bad.xlsx", "bad.pdf", "bad.txt"):
            response = self.upload("2", file=SimpleUploadedFile(name, b"wrong type"))
            self.assertEqual(response.status_code, 400)
        self.assertEqual(MarkerDocument.objects.count(), 1)
        self.assertEqual(len(list(self.root.rglob("*.pdf"))), 1)

    def test_error_after_upload_removes_file_and_rolls_back(self):
        with patch("registry.views.audit", side_effect=OSError("test")), self.assertLogs("registry.views"):
            self.assertEqual(self.upload().status_code, 500)
        self.assertFalse(any(path.is_file() for path in self.root.rglob("*")))
        self.assertFalse(MarkerDocument.objects.exists())

    def test_review_and_upload_require_csrf(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.lead)
        self.assertEqual(client.post(self.url, {}).status_code, 403)
        self.assertEqual(client.post(reverse("marker_review"), {}, content_type="application/json").status_code, 403)
