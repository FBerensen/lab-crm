"""Движение образцов. Имена мест зафиксированы на момент операции."""
from django.conf import settings
from django.db import models
from django.utils import timezone


class SampleCustody(models.Model):
    class Action(models.TextChoices):
        MOVE = "move", "Перемещение"
        ISSUE = "issue", "Выдача"
        RETURN = "return", "Возврат"

    sample = models.ForeignKey("lab.Sample", on_delete=models.PROTECT, related_name="custody_events")
    revision = models.PositiveIntegerField()
    action = models.CharField(max_length=8, choices=Action.choices)
    day = models.DateField(default=timezone.localdate)
    source_name = models.CharField(max_length=240, blank=True)
    target_name = models.CharField(max_length=240, blank=True)
    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+", null=True, blank=True,
    )
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    comment = models.CharField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        app_label = "lab"
        verbose_name = "Движение образца"
        verbose_name_plural = "Движения образцов"
        ordering = ["-revision"]
        constraints = [
            models.UniqueConstraint(fields=["sample", "revision"], name="sample_custody_revision"),
            models.CheckConstraint(
                condition=(
                    models.Q(action="issue", recipient__isnull=False, target_name="")
                    | (models.Q(action="return", recipient__isnull=False) & ~models.Q(target_name=""))
                    | (models.Q(action="move", recipient__isnull=True) & ~models.Q(target_name=""))
                ),
                name="sample_custody_direction",
            ),
        ]
