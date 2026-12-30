"""Подписанные версии заключений из электронного паспорта образца."""
from pathlib import Path
from uuid import uuid4

from django.conf import settings
from django.db import models


def record_file(instance, filename):
    extension = Path(filename).suffix.lower()
    return f"sample-records/{instance.author_id}/{instance.sample_id}/{uuid4().hex}{extension}"


class SampleRecord(models.Model):
    class State(models.TextChoices):
        PENDING = "pending", "На рассмотрении"
        RETURNED = "returned", "Возвращено"
        CURRENT = "current", "Утверждено"
        ARCHIVED = "archived", "В архиве"

    sample = models.ForeignKey("lab.Sample", on_delete=models.PROTECT, related_name="records")
    text = models.TextField("Заключение", max_length=4000)
    file = models.FileField("Вложение", upload_to=record_file, max_length=160, blank=True)
    original_name = models.CharField(max_length=255, blank=True, editable=False)
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    state = models.CharField(max_length=12, choices=State.choices, default=State.PENDING, editable=False)
    reviewer = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, editable=False,
        related_name="reviewed_sample_records",
    )
    reviewed_at = models.DateTimeField(null=True, editable=False)
    comment = models.CharField("Комментарий руководителя", max_length=500, blank=True, editable=False)

    class Meta:
        app_label = "lab"
        verbose_name = "Заключение по образцу"
        verbose_name_plural = "Заключения по образцам"
        ordering = ["-pk"]
        indexes = [models.Index(fields=["sample", "-id"], name="sample_record_history")]
        constraints = [
            models.UniqueConstraint(
                fields=["sample"], condition=models.Q(state="current"), name="sample_record_current",
            ),
            models.CheckConstraint(
                condition=models.Q(state="pending", reviewer__isnull=True, reviewed_at__isnull=True) |
                models.Q(state__in=["current", "returned", "archived"], reviewer__isnull=False, reviewed_at__isnull=False),
                name="sample_record_decision",
            ),
        ]


class SamplePreparation(models.Model):
    """Фактические данные конкретной пробы, а не всего каталожного номера."""

    sample = models.OneToOneField("lab.Sample", on_delete=models.CASCADE, related_name="preparation")
    extraction_method = models.CharField("Метод выделения ДНК", max_length=160, blank=True)
    extracted_on = models.DateField("Дата выделения ДНК", null=True, blank=True)
    rnase = models.BooleanField("Очистка РНКазой", null=True, blank=True)
    solvent = models.CharField("Растворитель", max_length=160, blank=True)
    revision = models.PositiveIntegerField(default=0, editable=False)
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, editable=False)

    class Meta:
        app_label = "lab"
        verbose_name = "Данные пробы"
        verbose_name_plural = "Данные проб"
        permissions = [("view_all_passports", "Просмотр всех проб в каталоге")]
