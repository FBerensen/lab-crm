"""Принадлежность к лаборатории хранится отдельно от прав сотрудника."""
from django.conf import settings
from django.contrib.auth.models import Group, User
from django.db import models


class Laboratory(models.Model):
    name = models.CharField("Название лаборатории", max_length=180, unique=True)
    registration_open = models.BooleanField(
        "Открыта для регистрации", default=True,
        help_text="Если снять флажок, лаборатория исчезнет из формы регистрации. Текущий состав сохранится.",
    )

    class Meta:
        app_label = "lab"
        ordering = ["name"]
        verbose_name = "Лаборатория"
        verbose_name_plural = "Лаборатории"

    def __str__(self):
        return self.name


class LaboratoryMembership(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="lab_membership",
        verbose_name="Сотрудник",
    )
    laboratory = models.ForeignKey(
        Laboratory, on_delete=models.PROTECT, related_name="memberships", verbose_name="Лаборатория",
    )
    pending = models.BooleanField("Ожидает подтверждения", default=False)

    class Meta:
        app_label = "lab"
        verbose_name = "Лаборатория сотрудника"
        verbose_name_plural = "Состав лабораторий"

    def __str__(self):
        return f"{self.user} · {self.laboratory}"
