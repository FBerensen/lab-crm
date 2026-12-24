from decimal import Decimal
from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.utils import timezone
from lab.models import Sample, StoragePlace, SourceBlock
from electrophoresis.models import ElectrophoresisLane

USER = settings.AUTH_USER_MODEL


class NatCenterBatch(models.Model):
    class QCStatus(models.TextChoices):
        PENDING = ("pending", "Ожидает оценки QC")
        PASSED = ("passed", "Годна (в работу / хранение)")
        NEEDS_CLEANUP = ("needs_cleanup", "Требуется очистка")
        RE_EXTRACT = ("re_extract", "Перевыделить ДНК")

    crop = models.CharField("Культура (например, Пшеница, Ячмень, Картофель)", max_length=120, db_index=True)
    sample = models.ForeignKey(Sample, on_delete=models.PROTECT, related_name="natcenter_records", verbose_name="Образец / Проба")
    extraction_method = models.CharField("Метод выделения ДНК", max_length=160, default="CTAB")
    extracted_on = models.DateField("Дата выделения", default=timezone.localdate)
    extracted_by = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="natcenter_extractions", verbose_name="Кто выделял")

    concentration_ng_ul = models.DecimalField("Концентрация ДНК, нг/мкл", max_digits=9, decimal_places=2, null=True, blank=True, validators=[MinValueValidator(Decimal("0"))])
    ratio_260_280 = models.DecimalField("A260/A280 (чистота белки)", max_digits=5, decimal_places=2, null=True, blank=True)
    ratio_260_230 = models.DecimalField("A260/A230 (соли/фенол)", max_digits=5, decimal_places=2, null=True, blank=True)
    gel_lane = models.ForeignKey(ElectrophoresisLane, on_delete=models.SET_NULL, null=True, blank=True, related_name="natcenter_batches", verbose_name="Дорожка контроля на форезе")
    qc_status = models.CharField("Статус качества ДНК (QC)", max_length=20, choices=QCStatus.choices, default=QCStatus.PENDING)
    notes = models.TextField("Примечания по выделению и качеству", blank=True)
    created_at = models.DateTimeField("Создано", auto_now_add=True)

    def __str__(self):
        return f"Наццентр · {self.crop} · {self.sample.code} ({self.get_qc_status_display()})"

    class Meta:
        app_label = "lab"
        verbose_name = "Запись Наццентра (ДНК и QC)"
        verbose_name_plural = "Наццентр: культуры, выделение и качество ДНК"
        ordering = ["-extracted_on", "-pk"]


class NatCenterAliquot(models.Model):
    batch = models.ForeignKey(NatCenterBatch, on_delete=models.CASCADE, related_name="aliquots", verbose_name="Запись Наццентра")
    label = models.CharField("Назначение аликвоты (Сток / Рабочая 20 нг/мкл / Дубль)", max_length=120, default="Сток")
    volume_ul = models.DecimalField("Объём, мкл", max_digits=8, decimal_places=2, validators=[MinValueValidator(Decimal("0.10"))])
    concentration_ng_ul = models.DecimalField("Концентрация, нг/мкл", max_digits=9, decimal_places=2, null=True, blank=True)
    storage_place = models.ForeignKey(StoragePlace, on_delete=models.PROTECT, null=True, blank=True, related_name="natcenter_aliquots", verbose_name="Место хранения")
    source_block = models.ForeignKey(SourceBlock, on_delete=models.PROTECT, null=True, blank=True, related_name="natcenter_aliquots", verbose_name="Планшет 96 лунок (если в блоке)")
    well_position = models.CharField("Позиция в коробке / лунка (например, A1)", max_length=20, blank=True)
    created_at = models.DateTimeField("Создано", auto_now_add=True)

    def __str__(self):
        return f"{self.label} · {self.volume_ul} мкл ({self.storage_place or 'место не указано'})"

    class Meta:
        app_label = "lab"
        verbose_name = "Аликвота Наццентра"
        verbose_name_plural = "Аликвоты и хранение (Наццентр)"
        ordering = ["pk"]
