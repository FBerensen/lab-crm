from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.utils import timezone

from assays.models import AssaySetup, AssayComponent
from assays.services import (
    calculate_annealing_pair,
    calculate_gradient_layout,
    calculate_master_mix,
    export_assay_to_author_folder,
)
from equipment.models import Instrument, InstrumentBooking
from natcenter.models import NatCenterBatch, NatCenterAliquot
from knowledge.models import KnowledgeArticle
from lab.models import Project, Sample, StoragePlace


class LimsV4ModulesTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.user = User.objects.create_user(username="researcher1", is_staff=True, is_active=True)

    def test_ta_and_gradient_calculators(self):
        pair = calculate_annealing_pair("ATGCGTACGTAGCTAGCTAG", "CGTAGCTAGCTACGTACGTA", polymerase="taq")
        self.assertEqual(pair["forward"]["length"], 20)
        self.assertIsNotNone(pair["recommended_ta_c"])

        c1000 = calculate_gradient_layout(54, 64, "c1000")
        self.assertEqual(len(c1000["zones"]), 8)
        self.assertEqual(c1000["zones"][0]["zone"], "Ряд A")
        self.assertEqual(c1000["zones"][0]["temp_c"], 64.0)
        self.assertEqual(c1000["zones"][-1]["temp_c"], 54.0)

        epp = calculate_gradient_layout(54, 64, "eppendorf")
        self.assertEqual(len(epp["zones"]), 12)
        self.assertEqual(epp["zones"][0]["temp_c"], 54.0)
        self.assertEqual(epp["zones"][-1]["temp_c"], 64.0)

    def test_master_mix_and_author_folder_export(self):
        mix = calculate_master_mix([{"name": "Буфер 10×", "volume_per_rxn_ul": 2.5}], samples_count=16, controls_count=2, extra_percent=10)
        self.assertEqual(mix["effective_reactions"], 19.8)
        self.assertEqual(mix["rows"][0]["total_volume_ul"], 49.5)

        assay = AssaySetup.objects.create(
            actor=self.user, assay_type="pcr", title="Xgwm261",
            samples_count=16, controls_count=2, extra_percent=Decimal("10"),
        )
        AssayComponent.objects.create(assay=assay, name="Буфер 10×", volume_per_rxn_ul=Decimal("2.5"))
        with TemporaryDirectory() as root, self.settings(MEDIA_ROOT=root):
            rel_path = export_assay_to_author_folder(assay)
            self.assertIn("researcher1", rel_path)
            full_path = (Path(root) / rel_path).resolve()
            self.assertTrue(full_path.is_relative_to(Path(root).resolve()))
            self.assertTrue(full_path.is_file())

    def test_equipment_booking_prevents_overlap(self):
        inst = Instrument.objects.create(name="C1000 Test", code="C1000-TST", kind="thermocycler", gradient_axis="rows_a_h")
        now = timezone.now()
        InstrumentBooking.objects.create(
            instrument=inst, user=self.user,
            start_time=now, end_time=now + timedelta(hours=2), purpose="ПЦР 1",
        )
        with self.assertRaises(ValidationError):
            InstrumentBooking.objects.create(
                instrument=inst, user=self.user,
                start_time=now + timedelta(hours=1), end_time=now + timedelta(hours=3), purpose="Пересечение",
            )

    def test_natcenter_and_knowledge_seeded(self):
        project = Project.objects.create(title="Наццентр", kind="Госзадание", manager=self.user)
        sample = Sample.objects.create(series="NC", number="1", project=project, kind="ДНК")
        place = StoragePlace.objects.create(name="Морозилка -20 Наццентр")
        batch = NatCenterBatch.objects.create(
            crop="Пшеница мягкая", sample=sample, extraction_method="CTAB",
            extracted_by=self.user, concentration_ng_ul=Decimal("145.5"),
            ratio_260_280=Decimal("1.88"), qc_status="passed",
        )
        aliquot = NatCenterAliquot.objects.create(
            batch=batch, label="Сток", volume_ul=Decimal("50"), storage_place=place, well_position="A1",
        )
        self.assertEqual(batch.aliquots.count(), 1)
        self.assertEqual(aliquot.well_position, "A1")
        self.assertTrue(KnowledgeArticle.objects.filter(context_module="electrophoresis").exists())
