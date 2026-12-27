"""Паспорта растений, партии, хронология и учёт затрат в общем приложении lab."""
from uuid import uuid4

from django.conf import settings
from django.db import models
from django.db.models import Q


class PlantBatch(models.Model):
    code = models.CharField(max_length=80)
    code_key = models.CharField(max_length=320, unique=True, editable=False)
    title = models.CharField(max_length=200)
    date = models.DateField()
    prepared_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    note = models.TextField(blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    search_text = models.TextField(editable=False)

    class Meta:
        app_label = "lab"
        verbose_name = "Партия среды"
        verbose_name_plural = "Партии сред"


class PlantCard(models.Model):
    class Status(models.TextChoices):
        REGISTERED = "registered", "Зарегистрирован"
        ACTIVE = "active", "В работе"
        REVIEW = "review", "На проверке"
        TRANSFERRED = "transferred", "Передан"
        ARCHIVED = "archived", "В архиве"

    token = models.UUIDField(unique=True, default=uuid4, editable=False)
    code = models.CharField(max_length=80)
    code_key = models.CharField(max_length=320, unique=True, editable=False)
    crop = models.CharField(max_length=160)
    variety = models.CharField(max_length=160, blank=True)
    catalogue = models.CharField(max_length=160, blank=True)
    origin = models.CharField(max_length=240, blank=True)
    parent = models.ForeignKey("self", on_delete=models.PROTECT, related_name="children", null=True, blank=True)
    date = models.DateField()
    batch = models.ForeignKey(PlantBatch, on_delete=models.PROTECT, related_name="cards", null=True, blank=True)
    location = models.CharField(max_length=240, blank=True)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.ACTIVE, db_index=True)
    quantity = models.PositiveIntegerField()
    note = models.TextField(blank=True)
    revision = models.PositiveIntegerField(default=1)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    search_text = models.TextField(editable=False)

    class Meta:
        app_label = "lab"
        verbose_name = "Паспорт МКР"
        verbose_name_plural = "Паспорта МКР"


class PlantLabelRun(models.Model):
    """Строка задания. Общий uid и порядок сохраняются при повторе запроса."""
    uid = models.UUIDField(editable=False)
    position = models.PositiveSmallIntegerField(default=0)
    card = models.ForeignKey(PlantCard, on_delete=models.PROTECT, related_name="label_runs")
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    revision = models.PositiveIntegerField()
    count = models.PositiveSmallIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        app_label = "lab"
        verbose_name = "Выпуск этикеток МКР"
        constraints = [
            models.CheckConstraint(condition=Q(count__gte=1, count__lte=50), name="plant_label_run_size"),
            models.UniqueConstraint(fields=("uid", "position"), name="plant_print_position"),
            models.UniqueConstraint(fields=("uid", "card"), name="plant_print_card"),
        ]


class PlantLabel(models.Model):
    run = models.ForeignKey(PlantLabelRun, on_delete=models.PROTECT, related_name="labels")
    token = models.UUIDField(unique=True, default=uuid4, editable=False)

    @property
    def serial(self):
        return f"L{self.pk:06d}-{self.token.hex[:6].upper()}"

    class Meta:
        app_label = "lab"
        verbose_name = "Этикетка МКР"


def single_target():
    return (Q(card__isnull=False, batch__isnull=True) | Q(card__isnull=True, batch__isnull=False))


class PlantCost(models.Model):
    class Kind(models.TextChoices):
        MATERIAL = "material", "Расходники"
        LABOR = "labor", "Труд"
        SERVICE = "service", "Услуги"
        OTHER = "other", "Прочее"

    card = models.ForeignKey(PlantCard, on_delete=models.PROTECT, related_name="costs", null=True)
    batch = models.ForeignKey(PlantBatch, on_delete=models.PROTECT, related_name="costs", null=True)
    movement = models.OneToOneField("lab.Movement", on_delete=models.PROTECT, null=True, related_name="plant_cost")
    date = models.DateField()
    kind = models.CharField(max_length=10, choices=Kind.choices)
    title = models.CharField(max_length=240)
    quantity = models.DecimalField(max_digits=16, decimal_places=4)
    unit = models.CharField(max_length=20)
    price = models.DecimalField(max_digits=12, decimal_places=2)
    total = models.DecimalField(max_digits=24, decimal_places=2)
    note = models.TextField(blank=True)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        app_label = "lab"
        verbose_name = "Затрата МКР"
        verbose_name_plural = "Затраты МКР"
        constraints = [
            models.CheckConstraint(condition=single_target(), name="plant_cost_one_target"),
            models.CheckConstraint(condition=Q(quantity__gt=0, price__gte=0, total__gte=0), name="plant_cost_amounts"),
        ]


class PlantEvent(models.Model):
    """Единственный UID на действие, в том числе при повторной отправке с телефона."""
    uid = models.UUIDField(unique=True, default=uuid4)
    request_key = models.CharField(max_length=64)
    card = models.ForeignKey(PlantCard, on_delete=models.PROTECT, related_name="events", null=True)
    batch = models.ForeignKey(PlantBatch, on_delete=models.PROTECT, related_name="events", null=True)
    cost = models.OneToOneField(PlantCost, on_delete=models.PROTECT, null=True)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    at = models.DateTimeField(auto_now_add=True)
    title = models.CharField(max_length=120)
    comment = models.TextField(blank=True)
    changes = models.JSONField(default=list)

    class Meta:
        app_label = "lab"
        verbose_name = "Запись истории МКР"
        verbose_name_plural = "История МКР"
        constraints = [models.CheckConstraint(condition=single_target(), name="plant_event_one_target")]
