"""Архив отчётов Наццентра и личные уведомления руководителей."""
from django.conf import settings
from django.db import models


class NatCenterMonthlyReport(models.Model):
    month = models.DateField("Первый день отчётного месяца", unique=True)
    body = models.TextField("Содержание отчёта")
    created_at = models.DateTimeField("Сформирован", auto_now_add=True)

    class Meta:
        app_label = "lab"
        ordering = ["-month"]
        verbose_name = "Ежемесячный отчёт Наццентра"
        verbose_name_plural = "Ежемесячные отчёты Наццентра"
        constraints = [
            models.CheckConstraint(condition=models.Q(month__day=1), name="natcenter_report_first_day"),
        ]


class NatCenterReportDelivery(models.Model):
    report = models.ForeignKey(NatCenterMonthlyReport, on_delete=models.CASCADE, related_name="deliveries")
    recipient = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="natcenter_inbox")
    read_at = models.DateTimeField("Прочитано", null=True)
    sent_at = models.DateTimeField("Письмо отправлено", null=True)
    failed_at = models.DateTimeField("Ошибка отправки", null=True)
    claimed_at = models.DateTimeField("Начало отправки", null=True)

    class Meta:
        app_label = "lab"
        verbose_name = "Уведомление об отчёте Наццентра"
        verbose_name_plural = "Уведомления об отчётах Наццентра"
        constraints = [
            models.UniqueConstraint(fields=["report", "recipient"], name="natcenter_report_per_recipient"),
        ]
