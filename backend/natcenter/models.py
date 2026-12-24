from decimal import Decimal
from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.utils import timezone
from lab.models import Sample, StoragePlace, SourceBlock
from electrophoresis.models import ElectrophoresisLane

USER = settings.AUTH_USER_MODEL


class NatCenterAccession(models.Model):
    """Справочник, который руководитель загружает из утверждённого источника."""
    crop = models.CharField("Культура", max_length=120)
    crop_key = models.CharField(max_length=360, editable=False)
    catalog_number = models.CharField("№ кат. ВИР", max_length=80)
    variety = models.CharField("Сорт", max_length=200)
    created_by = models.ForeignKey(USER, on_delete=models.PROTECT, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.crop} · ВИР {self.catalog_number} · {self.variety}"

    class Meta:
        app_label = "lab"
        verbose_name = "Запись справочника ВИР"
        verbose_name_plural = "Справочник ВИР"
        constraints = [
            models.UniqueConstraint(fields=["crop_key", "catalog_number"], name="natcenter_catalog_per_crop"),
        ]


class NatCenterBatch(models.Model):
    class QCStatus(models.TextChoices):
        PENDING = ("pending", "Ожидает оценки QC")
        PASSED = ("passed", "Годна (в работу / хранение)")
        NEEDS_CLEANUP = ("needs_cleanup", "Требуется очистка")
        RE_EXTRACT = ("re_extract", "Перевыделить ДНК")

    crop = models.CharField("Культура (например, Пшеница, Ячмень, Картофель)", max_length=120, db_index=True)
    intake_code = models.CharField("Код при регистрации", max_length=120, blank=True, editable=False)
    intake_key = models.CharField(max_length=360, null=True, unique=True, editable=False)
    registered_by = models.ForeignKey(
        USER, on_delete=models.PROTECT, related_name="natcenter_registrations", editable=False,
        null=True, verbose_name="Зарегистрировал",
    )
    accession = models.ForeignKey(
        NatCenterAccession, on_delete=models.PROTECT, null=True, editable=False, verbose_name="Сорт по каталогу ВИР",
    )
    verified_by = models.ForeignKey(
        USER, on_delete=models.PROTECT, related_name="natcenter_verifications", editable=False,
        null=True, verbose_name="Сверил номер",
    )
    verified_at = models.DateTimeField(null=True, editable=False, verbose_name="Дата сверки")
    revision = models.PositiveIntegerField(default=0, editable=False)
    sample = models.ForeignKey(Sample, null=True, on_delete=models.PROTECT, related_name="natcenter_records", verbose_name="Образец / Проба")
    extraction_method = models.CharField("Метод выделения ДНК", max_length=160, default="CTAB", blank=True)
    extracted_on = models.DateField("Дата выделения", null=True, default=timezone.localdate)
    extracted_by = models.ForeignKey(USER, null=True, on_delete=models.PROTECT, related_name="natcenter_extractions", verbose_name="Кто выделял")

    concentration_ng_ul = models.DecimalField("Концентрация ДНК, нг/мкл", max_digits=9, decimal_places=2, null=True, blank=True, validators=[MinValueValidator(Decimal("0"))])
    ratio_260_280 = models.DecimalField("A260/A280 (чистота белки)", max_digits=5, decimal_places=2, null=True, blank=True)
    ratio_260_230 = models.DecimalField("A260/A230 (соли/фенол)", max_digits=5, decimal_places=2, null=True, blank=True)
    gel_lane = models.ForeignKey(ElectrophoresisLane, on_delete=models.SET_NULL, null=True, blank=True, related_name="natcenter_batches", verbose_name="Дорожка контроля на форезе")
    qc_status = models.CharField("Статус качества ДНК (QC)", max_length=20, choices=QCStatus.choices, default=QCStatus.PENDING)
    notes = models.TextField("Примечания по выделению и качеству", blank=True)
    created_at = models.DateTimeField("Создано", auto_now_add=True)

    @property
    def display_code(self):
        return self.intake_code or self.sample.code

    def __str__(self):
        return f"Наццентр · {self.crop} · {self.display_code} ({self.get_qc_status_display()})"

    class Meta:
        app_label = "lab"
        verbose_name = "Запись Наццентра (ДНК и QC)"
        verbose_name_plural = "Наццентр: культуры, выделение и качество ДНК"
        ordering = ["-extracted_on", "-pk"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(sample__isnull=False) | ~models.Q(intake_code=""),
                name="natcenter_has_sample_code",
            ),
            models.CheckConstraint(
                condition=(models.Q(extracted_on__isnull=True, extracted_by__isnull=True)
                           | models.Q(extracted_on__isnull=False, extracted_by__isnull=False)),
                name="natcenter_extraction_has_actor_and_date",
            ),
        ]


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


class NatCenterStageEvent(models.Model):
    """Отметки не удаляются. Для каждого этапа действует последняя запись."""

    class Stage(models.TextChoices):
        GERMINATION = "germination", "Проращивание"
        FIXATION = "fixation", "Фиксация"
        EXTRACTION = "extraction", "Выделение ДНК"
        MEASUREMENT = "measurement", "Концентрация"

    class Status(models.TextChoices):
        PENDING = "pending", "Нет отметки"
        DONE = "done", "Выполнено"
        FAILED = "failed", "Не удалось"

    batch = models.ForeignKey(NatCenterBatch, on_delete=models.PROTECT, related_name="events")
    stage = models.CharField(max_length=16, choices=Stage.choices)
    status = models.CharField(max_length=10, choices=Status.choices)
    actor = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="natcenter_events")
    actor_participated = models.BooleanField(default=True)
    # Список коллег не включает автора, его участие хранится отдельным флагом.
    teammates = models.ManyToManyField(USER, blank=True, related_name="natcenter_team_events")
    recorded_at = models.DateTimeField(auto_now_add=True)
    worked_on = models.DateField("Дата работы", default=timezone.localdate, db_index=True)
    comment = models.CharField(max_length=500, blank=True)
    concentration = models.DecimalField(max_digits=9, decimal_places=2, null=True)
    current = models.BooleanField(default=True)

    class Meta:
        app_label = "lab"
        ordering = ["-pk"]
        constraints = [
            models.UniqueConstraint(fields=["batch", "stage"], condition=models.Q(current=True),
                                    name="natcenter_one_current_stage"),
            models.CheckConstraint(
                condition=models.Q(concentration__isnull=True)
                | models.Q(stage="measurement", status="done", concentration__gte=0),
                name="natcenter_measurement_value",
            ),
        ]


class NatCenterWorkTotal(models.Model):
    """Отдельный итог по количеству, когда индивидуальные коды не перечислены."""
    request_id = models.UUIDField(unique=True, editable=False)
    stage = models.CharField(max_length=16, choices=NatCenterStageEvent.Stage.choices)
    quantity = models.PositiveIntegerField()
    worked_on = models.DateField(db_index=True)
    comment = models.CharField(max_length=500, blank=True)
    actor = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="natcenter_reports")
    participants = models.ManyToManyField(USER, related_name="natcenter_work_totals")
    created_at = models.DateTimeField(auto_now_add=True)
    removed_at = models.DateTimeField(null=True)
    removed_by = models.ForeignKey(USER, on_delete=models.PROTECT, null=True, related_name="natcenter_removed_totals")

    class Meta:
        app_label = "lab"
        ordering = ["-worked_on", "-pk"]
        constraints = [
            models.CheckConstraint(condition=models.Q(quantity__gte=1, quantity__lte=1000000),
                                   name="natcenter_total_bounds"),
        ]


class NatCenterAnnualGoal(models.Model):
    """План Наццентра на календарный год и версия последней правки."""

    year = models.PositiveSmallIntegerField("Год", primary_key=True)
    target = models.PositiveIntegerField("План по образцам")
    revision = models.PositiveIntegerField(default=0, editable=False)
    updated_by = models.ForeignKey(USER, on_delete=models.PROTECT, null=True, editable=False)
    updated_at = models.DateTimeField(null=True, editable=False)

    class Meta:
        app_label = "lab"
        verbose_name = "Годовой план Наццентра"
        verbose_name_plural = "Годовые планы Наццентра"
        constraints = [
            models.CheckConstraint(condition=models.Q(year__range=(2000, 2100)), name="natcenter_goal_year"),
            models.CheckConstraint(condition=models.Q(target__gt=0), name="natcenter_goal_positive"),
        ]


class NatCenterCropGoal(models.Model):
    plan = models.ForeignKey(NatCenterAnnualGoal, on_delete=models.CASCADE, related_name="crops")
    crop = models.CharField("Культура", max_length=120)
    crop_key = models.CharField(max_length=360, editable=False)
    target = models.PositiveIntegerField("План по культуре")

    class Meta:
        app_label = "lab"
        verbose_name = "План Наццентра по культуре"
        verbose_name_plural = "Планы Наццентра по культурам"
        constraints = [
            models.UniqueConstraint(fields=["plan", "crop_key"], name="natcenter_goal_crop_unique"),
            models.CheckConstraint(condition=models.Q(target__gt=0), name="natcenter_crop_goal_positive"),
        ]
