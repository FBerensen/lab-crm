from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models, router, transaction
from django.db.models import Q, F
from django.utils import timezone
from lab.models import Task

USER = settings.AUTH_USER_MODEL


class Instrument(models.Model):
    class Section(models.TextChoices):
        PCR = "pcr", "ПЦР"
        GELS = "gels", "Форезы"
        EXTRACTION = "extraction", "Выделение"
        OTHER = "other", "Остальные"

    class Kind(models.TextChoices):
        THERMOCYCLER = ("thermocycler", "Амплификатор (ПЦР)")
        ELECTROPHORESIS = ("electrophoresis", "Камера фореза / источник питания")
        SEQUENCER = ("sequencer", "Секвенатор / Фрагментник (Нанофор 05)")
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


class InstrumentBooking(models.Model):
    instrument = models.ForeignKey(Instrument, on_delete=models.PROTECT, related_name="bookings", verbose_name="Прибор")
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
        if self.instrument_id is None:
            return  # Обязательность поля проверяет full_clean().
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
            self.full_clean()
            super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.instrument.name} · {self.time_range()} ({self.user.username})"

    class Meta:
        app_label = "lab"
        verbose_name = "Запись на прибор"
        verbose_name_plural = "Журнал записи на приборы"
        ordering = ["-start_time"]
        constraints = [
            models.CheckConstraint(condition=Q(end_time__gt=F("start_time")), name="booking_end_after_start"),
        ]
