from pathlib import Path
from uuid import uuid4

from django.conf import settings
from django.db import models
from django.utils import timezone


def author_folder(instance, filename):
    # Идентификатор не меняется при переименовании пользователя.
    extension = Path(filename).suffix.lower()
    return f"documents/{instance.author_id}/{timezone.localdate():%Y/%m}/{uuid4().hex}{extension}"


class MarkerDocument(models.Model):
    class Kind(models.TextChoices):
        PCR = "pcr", "ПЦР"
        RESTRICTION = "restriction", "Рестрикция"
        SEQUENCING = "sequencing", "Секвенирование"
        FRAGMENT = "fragment", "Фрагментный анализ"

    class State(models.TextChoices):
        DRAFT = "draft", "На рассмотрении"
        CURRENT = "current", "Апробирован"
        ARCHIVED = "archived", "В архиве"

    crop = models.CharField("Культура", max_length=100, blank=True, default="")
    marker = models.CharField("Маркер", max_length=80)
    kind = models.CharField("Направление", max_length=20, choices=Kind.choices)
    version = models.CharField("Версия", max_length=40)
    title = models.CharField("Название документа", max_length=200)
    paper_ref = models.CharField("Номер бумажного экземпляра", max_length=120, blank=True)
    file = models.FileField("Файл", upload_to=author_folder)
    original_name = models.CharField(max_length=255, editable=False)
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    state = models.CharField(max_length=12, choices=State.choices, default=State.DRAFT, editable=False)
    reviewer = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, editable=False,
        related_name="reviewed_marker_documents", on_delete=models.PROTECT,
    )
    reviewed_at = models.DateTimeField(null=True, editable=False)

    class Meta:
        app_label = "lab"
        verbose_name = "Документ маркера"
        verbose_name_plural = "Документы маркеров"
        ordering = ["marker", "kind", "-created_at", "-pk"]
        constraints = [
            models.UniqueConstraint(fields=["crop", "marker", "kind", "version"], name="unique_marker_revision"),
            models.UniqueConstraint(
                fields=["crop", "marker", "kind"], condition=models.Q(state="current"),
                name="one_current_marker_document",
            ),
            models.CheckConstraint(
                condition=~models.Q(state="current") |
                models.Q(reviewer__isnull=False, reviewed_at__isnull=False),
                name="marker_current_requires_review",
            ),
        ]
