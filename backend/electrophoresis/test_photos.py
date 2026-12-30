from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.utils import timezone
from PIL import Image

from lab.models import Audit, Project, Sample, SourceBlock, SourceBlockWell, Task
from samples.access import LIMITED
from .models import ElectrophoresisGel, ElectrophoresisLane, GelPhoto


def image_bytes(fmt="PNG"):
    stream = BytesIO()
    Image.new("RGB", (4, 3)).save(stream, format=fmt)
    return stream.getvalue()


class GelPhotoTests(TestCase):
    journal = "/api/electrophoresis/"

    @classmethod
    def setUpTestData(cls):
        user = get_user_model().objects.create_user
        cls.author = user("operator", is_staff=True)
        cls.leader = user("head", is_staff=True, is_superuser=True)
        cls.staff = user("staff", is_staff=True)
        cls.other = user("other", is_staff=True)
        cls.other.groups.add(Group.objects.get_or_create(name=LIMITED)[0])
        project = Project.objects.create(title="Проект", kind="Проект", manager=cls.leader)
        task = Task.objects.create(title="Учёт", project=project, owner=cls.author,
                                   reviewer=cls.leader, due=timezone.localdate())
        sample = Sample.objects.create(series="EL", number="1", kind="Другое", project=project)
        cls.gel = ElectrophoresisGel.objects.create(actor=cls.author, task=task)
        ElectrophoresisLane.objects.create(gel=cls.gel, sample=sample, lane_number=1)
        owners = {"created_by": cls.author, "updated_by": cls.author}
        cls.block = SourceBlock.objects.create(name="Север", default_dna_ul=0, default_water_ul=0, **owners)
        cls.unrelated = SourceBlock.objects.create(name="Юг", default_dna_ul=0, default_water_ul=0, **owners)
        SourceBlockWell.objects.create(block=cls.block, sample=sample, row="A", column=1,
                                       dna_ul=0, water_ul=0, **owners)
        cls.path = f"{cls.journal}{cls.gel.pk}/"

    def setUp(self):
        media = TemporaryDirectory()
        self.addCleanup(media.cleanup)
        self.media = Path(media.name)
        storage = self.settings(MEDIA_ROOT=self.media)
        storage.enable()
        self.addCleanup(storage.disable)
        self.client.force_login(self.author)

    def upload(self, file=None, **extra):
        if file is None:
            file = SimpleUploadedFile("personal-name.png", image_bytes(), content_type="image/png")
        return self.client.post(self.path + "photos/", {"file": file, **extra})

    def test_journal_snapshot_download_and_retry(self):
        response = self.client.get(self.path + "blocks/", {"q": "север"})
        self.assertEqual([b["id"] for b in response.json()["rows"]], [self.block.pk])
        fields = {"block_id": self.block.pk, "block_revision": self.block.revision}
        response = self.upload(**fields)
        self.assertEqual(response.status_code, 201)
        photo = response.json()["photo"]
        self.assertNotIn("personal-name", GelPhoto.objects.get().file.name)
        self.assertTrue(Audit.objects.filter(entity="lab.GelPhoto", actor=self.author).exists())
        self.assertFalse(self.upload(**fields).json()["created"])
        self.assertEqual(self.upload().status_code, 409)
        self.assertEqual(GelPhoto.objects.count(), 1)
        self.block.name = "Новая версия"
        self.block.revision += 1
        self.block.save()
        row = self.client.get(self.journal, {"block": self.block.code}).json()["gels"][0]
        self.assertEqual(row["photos"], [photo])
        self.assertIn("Север", photo["block"])
        self.assertEqual(self.client.get(self.journal, {"block": self.unrelated.pk}).json()["total"], 0)
        download = self.client.get(photo["url"], {"download": "1"})
        self.assertIn("attachment", download["Content-Disposition"])
        self.assertIn("no-store", download["Cache-Control"])
        self.assertEqual(b"".join(download.streaming_content), image_bytes())

    def test_permissions_direct_url_and_journal(self):
        url = self.upload().json()["photo"]["url"]
        self.client.force_login(self.staff)
        self.assertFalse(self.client.get(self.journal).json()["gels"][0]["can_upload"])
        self.assertEqual(self.upload().status_code, 403)
        self.assertEqual(self.client.get(self.path + "blocks/").status_code, 403)
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.get(self.journal).json()["total"], 0)
        self.assertEqual(self.upload().status_code, 404)
        self.client.logout()
        self.assertEqual(self.client.get(url).status_code, 401)
        self.client.force_login(self.leader)
        response = self.upload(SimpleUploadedFile("disk.jpg", image_bytes("JPEG"), content_type="image/jpeg"))
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["photo"]["author"], "head")

    def test_stale_unrelated_and_invalid_files(self):
        self.assertEqual(self.upload(block_id=self.block.pk, block_revision=7).status_code, 409)
        self.assertEqual(self.upload(block_id=self.unrelated.pk, block_revision=0).status_code, 409)
        self.assertEqual(self.upload(block_id=self.block.pk).status_code, 400)
        for name, raw in [
            ("a.png", b"bad"), ("a.png", image_bytes("JPEG")),
            ("a.html", image_bytes()), ("a.png", image_bytes() + b"<script>"),
        ]:
            file = SimpleUploadedFile(name, raw, content_type="image/png")
            self.assertEqual(self.upload(file).status_code, 415)
        with patch("electrophoresis.photos.MAX_BYTES", 4):
            self.assertEqual(self.upload().status_code, 413)
        with patch("electrophoresis.photos.MAX_PHOTOS", 0):
            self.assertEqual(self.upload().status_code, 409)
        self.assertFalse(GelPhoto.objects.exists())
        self.assertFalse(list(self.media.iterdir()))

    def test_mixed_lanes_hidden_even_if_actor_is_limited(self):
        url = self.upload().json()["photo"]["url"]
        self.gel.actor = self.other
        self.gel.save(update_fields=["actor"])
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(self.journal).json()["gels"], [])
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.get(self.path + "blocks/").status_code, 404)

    def test_gallery_paginates_and_filters_by_record(self):
        ElectrophoresisGel.objects.bulk_create([
            ElectrophoresisGel(task=self.gel.task, actor=self.author) for _ in range(12)
        ])
        self.assertEqual(self.client.get(self.journal).json()["pages"], 2)
        page = self.client.get(self.journal, {"page": 2}).json()
        self.assertEqual([g["id"] for g in page["gels"]], [self.gel.pk])
        self.assertEqual(self.client.get(self.journal, {"gel": self.gel.pk}).json()["total"], 1)

    def test_failed_audit_rolls_back_file(self):
        with patch("electrophoresis.photos.record", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                self.upload()
        self.assertFalse(GelPhoto.objects.exists())
        self.assertFalse(list(self.media.rglob("*.png")))
