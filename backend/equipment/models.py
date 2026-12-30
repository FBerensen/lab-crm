from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import models, router, transaction
from django.db.models import Q, F
from django.utils import timezone
from lab.models import Task

USER = settings.AUTH_USER_MODEL


class Instrument(models.Model):
    class Section(models.TextChoices):
        PCR = "pcr", "ПЦР"
        GELS = "gels", "Гель-электрофорез"
        EXTRACTION = "extraction", "Выделение ДНК"
        OTHER = "other", "Генетические анализаторы"

    class Kind(models.TextChoices):
        THERMOCYCLER = ("thermocycler", "Амплификатор (ПЦР)")
        ELECTROPHORESIS = ("electrophoresis", "Камера фореза / источник питания")
        SEQUENCER = ("sequencer", "Генетический анализатор")
        AUTOCLAVE = ("autoclave", "Автоклав")
        CENTRIFUGE = ("centrifuge", "Центрифуга")
        NANODROP = ("nanodrop", "Спектрофотометр (NanoDrop / Qubit)")
        OTHER = ("other", "Другой прибор")

    class GradientAxis(models.TextChoices):
        NONE = ("none", "Без градиента")
        ROWS_A_H = ("rows_a_h", "Ряды A→H (Bio-Rad C1000, 8 зон)")
        COLS_1_12 = ("cols_1_12", "Колонки 1→12 (Eppendorf Mastercycler, 12 зон)")

    class Status(models.TextChoices):
        ACTIVE = ("active", "Исправен и доступен")
        MAINTENANCE = ("maintenance", "На техобслуживании (ТО)")
        BROKEN = ("broken", "Неисправен")

    name = models.CharField("Название прибора", max_length=160)
    code = models.CharField("Инвентарный / короткий код", max_length=60, unique=True)
    room = models.CharField("Комната / помещение", max_length=80, blank=True)
    kind = models.CharField("Тип прибора", max_length=30, choices=Kind.choices, default=Kind.THERMOCYCLER)
    booking_section = models.CharField(
        "Раздел расписания", max_length=16, choices=Section.choices, blank=True, default="",
        help_text="Оставьте пустым для автоматического выбора по типу прибора.",
    )
    gradient_axis = models.CharField("Схема градиента", max_length=20, choices=GradientAxis.choices, default=GradientAxis.NONE)
    status = models.CharField("Статус", max_length=20, choices=Status.choices, default=Status.ACTIVE)
    notes = models.TextField("Особенности / настройки", blank=True)
    service_required = models.BooleanField("Напоминать о регламентных работах каждые 14 дней", default=False)

    @property
    def section(self):
        return self.booking_section or {
            self.Kind.THERMOCYCLER: self.Section.PCR,
            self.Kind.ELECTROPHORESIS: self.Section.GELS,
            self.Kind.CENTRIFUGE: self.Section.EXTRACTION,
            self.Kind.NANODROP: self.Section.EXTRACTION,
        }.get(self.kind, self.Section.OTHER)

    def __str__(self):
        room_part = f" ({self.room})" if self.room else ""
        return f"{self.name}{room_part}"

    class Meta:
        app_label = "lab"
        verbose_name = "Прибор"
        verbose_name_plural = "Приборы лаборатории"
        ordering = ["kind", "name"]


class InstrumentService(models.Model):
    PERIOD = timedelta(days=14)
    instrument = models.ForeignKey(Instrument, on_delete=models.PROTECT, related_name="services", verbose_name="Прибор")
    performed_on = models.DateField("Дата выполнения")
    performed_by = models.ForeignKey(USER, on_delete=models.PROTECT, verbose_name="Сотрудник")
    recorded_at = models.DateTimeField("Время отметки", auto_now_add=True)

    class Meta:
        app_label = "lab"
        verbose_name = "Регламентная работа"
        verbose_name_plural = "Регламентные работы"
        ordering = ["-performed_on", "-pk"]
        constraints = [
            models.UniqueConstraint(fields=["instrument", "performed_on"], name="service_once_per_day"),
        ]


class InstrumentBooking(models.Model):
    class Activity(models.TextChoices):
        DNA = "dna", "Выделение ДНК без очистки"
        CLEANUP = "cleanup", "Очистка ДНК"
        FULL = "full", "Выделение ДНК (полный цикл)"
        RNA = "rna", "Выделение РНК"
        FIXATION = "fixation", "Фиксация материала"

    class Supply(models.TextChoices):
        NITROGEN = "nitrogen", "Азот"
        CLEAN_TOOLS = "clean_tools", "Чистые пестики / шпатели"
        MORTARS = "mortars", "Ступки / пестики"
        KITS = "kits", "Буферы / наборы"

    instrument = models.ForeignKey(Instrument, null=True, blank=True, on_delete=models.PROTECT,
                                   related_name="bookings", verbose_name="Прибор")
    activity = models.CharField("Вид работы", max_length=16, choices=Activity.choices, blank=True, default="")
    checklist = models.JSONField("Отметки наличия", blank=True, default=list)
    user = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="instrument_bookings", verbose_name="Сотрудник")
    start_time = models.DateTimeField("Начало")
    end_time = models.DateTimeField("Окончание")
    task = models.ForeignKey(Task, on_delete=models.PROTECT, null=True, blank=True, related_name="instrument_bookings", verbose_name="Задача")
    purpose = models.CharField("Цель / программа / комментарий", max_length=240)
    created_at = models.DateTimeField("Создано", auto_now_add=True)

    def time_range(self):
        start = timezone.localtime(self.start_time) if timezone.is_aware(self.start_time) else self.start_time
        end = timezone.localtime(self.end_time) if timezone.is_aware(self.end_time) else self.end_time
        end_format = "%H:%M" if start.date() == end.date() else "%d.%m %H:%M"
        return f"{start:%d.%m %H:%M}–{end.strftime(end_format)}"

    def clean(self):
        super().clean()
        if self.start_time and self.end_time and self.end_time <= self.start_time:
            raise ValidationError({"end_time": "Время окончания должно быть позже времени начала."})
        if self.activity:
            if self.instrument_id is not None:
                raise ValidationError({"instrument": "Для вида работы прибор не выбирают."})
            if (not isinstance(self.checklist, list) or len(self.checklist) > len(self.Supply)
                    or any(key not in self.Supply.values for key in self.checklist)
                    or len(set(self.checklist)) != len(self.checklist)):
                raise ValidationError("Проверьте отметки наличия.")
            # Работы сотрудников могут идти параллельно. Не допускаем повтора своей записи.
            if self.user_id and self.start_time and self.end_time and InstrumentBooking.objects.filter(
                user_id=self.user_id, activity=self.activity,
                start_time__lt=self.end_time, end_time__gt=self.start_time,
            ).exclude(pk=self.pk).exists():
                raise ValidationError("Вы уже записаны на эту работу в выбранное время.")
            return
        if self.instrument_id is None:
            raise ValidationError({"instrument": "Выберите прибор или вид работы."})
        if self.checklist:
            raise ValidationError("Отметки наличия доступны только для видов работ.")
        try:
            instrument = self.instrument
        except (Instrument.DoesNotExist, TypeError, ValueError):
            raise ValidationError({"instrument": "Прибор не найден."}) from None
        if instrument.status != Instrument.Status.ACTIVE:
            raise ValidationError({
                "instrument": f"Прибор «{instrument}» сейчас недоступен ({instrument.get_status_display()})."
            })
        if self.start_time and self.end_time:
            conflict = InstrumentBooking.objects.select_related("user").filter(
                instrument_id=self.instrument_id,
                start_time__lt=self.end_time,
                end_time__gt=self.start_time,
            ).exclude(pk=self.pk).first()
            if conflict:
                raise ValidationError(
                    f"Время пересекается с бронью сотрудника {conflict.user.get_full_name() or conflict.user.username} "
                    f"({conflict.time_range()})."
                )

    def save(self, *args, **kwargs):
        using = kwargs.get("using") or router.db_for_write(type(self), instance=self)
        with transaction.atomic(using=using):
            # Блокируем сам прибор до проверки, даже когда у него ещё нет броней.
            if self.instrument_id is not None:
                try:
                    instruments = Instrument.objects.using(using).select_for_update()
                    self.instrument = instruments.get(pk=self.instrument_id)
                except (Instrument.DoesNotExist, TypeError, ValueError):
                    raise ValidationError({"instrument": "Прибор не найден."}) from None
            elif self.activity and self.user_id:
                get_user_model().objects.using(using).select_for_update().filter(pk=self.user_id).exists()
            self.full_clean()
            super().save(*args, **kwargs)

    def __str__(self):
        target = self.get_activity_display() if self.activity else self.instrument.name
        return f"{target} · {self.time_range()} ({self.user.username})"

    class Meta:
        app_label = "lab"
        verbose_name = "Запись на прибор"
        verbose_name_plural = "Журнал записи на приборы"
        ordering = ["-start_time"]
        constraints = [
            models.CheckConstraint(condition=Q(end_time__gt=F("start_time")), name="booking_end_after_start"),
            models.CheckConstraint(
                condition=Q(instrument__isnull=False, activity="") | (Q(instrument__isnull=True) & ~Q(activity="")),
                name="booking_instrument_xor_activity",
            ),
        ]
