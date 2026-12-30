from decimal import Decimal
from django.core.validators import MinValueValidator, MaxValueValidator
from django.db import models
from lab.models import Dated, Task, Lot
from equipment.models import Instrument


class AssaySetup(Dated):
    class AssayType(models.TextChoices):
        PCR = ("pcr", "ПЦР (Амплификация)")
        RESTRICTION = ("restriction", "Рестрикция (CAPS / ферментативный гидролиз)")
        SANGER = ("sanger", "Секвенирование по Сэнгеру")
        FRAGMENT = ("fragment", "Фрагментный анализ (Нанофор 05)")

    assay_type = models.CharField("Тип постановки", max_length=20, choices=AssayType.choices, default=AssayType.PCR)
    title = models.CharField("Название постановки / маркер / ген", max_length=240)
    document = models.ForeignKey("lab.MarkerDocument", on_delete=models.PROTECT, null=True, blank=True,
                                 related_name="assays", verbose_name="Версия документа")
    block_ref = models.CharField("Блок / выборка", max_length=120, blank=True)
    paper_ref = models.CharField("Бумажный экземпляр", max_length=120, blank=True)
    axis_label = models.CharField("Обозначение оси", max_length=20, blank=True)
    protocol_preset = models.CharField("Протокол ВИР (пресет)", max_length=160, blank=True)
    task = models.ForeignKey(Task, on_delete=models.PROTECT, null=True, blank=True, related_name="assay_setups", verbose_name="Задача")
    instrument = models.ForeignKey(Instrument, on_delete=models.PROTECT, null=True, blank=True, related_name="assay_setups", verbose_name="Амплификатор / Прибор")

    # Блоки образцов (до 6 планшетов/выборок) + запас на пипетирование в реакциях (формат ВИР)
    blocks_json = models.JSONField(
        "Блоки образцов (планшет / ряды / реакций)",
        default=list,
        blank=True,
        help_text='Например: [{"plate": "Планшет 1", "strips": "1--12", "rxn": 96}]',
    )
    samples_count = models.PositiveIntegerField("Количество проб (N)", default=96, validators=[MinValueValidator(1)])
    controls_count = models.PositiveIntegerField("Количество контролей (+ / -)", default=0)
    extra_rxn = models.PositiveIntegerField("Запас на пипетирование (rxn)", default=8)
    extra_percent = models.DecimalField(
        "Запас мастер-микса, % (если не задан в rxn)",
        max_digits=5,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=[MinValueValidator(Decimal("0")), MaxValueValidator(Decimal("50"))],
    )

    reaction_volume_ul = models.DecimalField("Конечный объем 1 реакции, µL", max_digits=6, decimal_places=2, default=Decimal("20.00"))
    dna_volume_ul = models.DecimalField("Объем ДНК-матрицы на 1 rxn, µL", max_digits=6, decimal_places=2, default=Decimal("4.00"))
    dna_conc_ng_ul = models.DecimalField("Исх. концентрация ДНК, ng/µL", max_digits=7, decimal_places=2, default=Decimal("10.00"))
    split_tubes = models.PositiveSmallIntegerField("Делить Mastermix на пробирки", default=2, validators=[MinValueValidator(1)])

    forward_primer_seq = models.CharField("Праймер 1 (прямой F)", max_length=160, blank=True)
    reverse_primer_seq = models.CharField("Праймер 2 (обратный R1)", max_length=160, blank=True)
    primer_3_seq = models.CharField("Праймер 3 (обратный R2 / 3-й праймер)", max_length=160, blank=True)
    primer_4_seq = models.CharField("Праймер 4 (доп. мультиплекс)", max_length=160, blank=True)

    polymerase_kind = models.CharField(
        "Полимераза / Буфер",
        max_length=20,
        choices=[("taq", "Стандартная Taq"), ("q5", "Q5 High-Fidelity"), ("phusion", "Phusion"), ("restriction", "Рестриктаза")],
        default="taq",
    )
    annealing_temp_c = models.DecimalField("Температура отжига (Ta), °C", max_digits=5, decimal_places=2, null=True, blank=True)
    gradient_min_c = models.DecimalField("Градиент: мин °C", max_digits=5, decimal_places=2, null=True, blank=True)
    gradient_max_c = models.DecimalField("Градиент: макс °C", max_digits=5, decimal_places=2, null=True, blank=True)

    program_1 = models.CharField("Программа амплификации 1", max_length=120, blank=True)
    program_2 = models.CharField("Программа амплификации 2", max_length=120, blank=True)
    program_notes = models.TextField("Примечание", blank=True)
    journal_file_path = models.CharField("Дубль в папке автора (путь к файлу)", max_length=500, blank=True, editable=False)

    @property
    def mastermix_per_rxn_ul(self):
        return (self.reaction_volume_ul - self.dna_volume_ul).quantize(Decimal("0.01"))

    @property
    def total_reactions_with_extra(self):
        if self.blocks_json:
            blocks_sum = sum(int(b.get("rxn") or 0) for b in self.blocks_json)
            if blocks_sum > 0:
                return Decimal(blocks_sum + int(self.extra_rxn or 0)).quantize(Decimal("0.01"))
        base = Decimal(self.samples_count + self.controls_count)
        if self.extra_rxn and not self.extra_percent:
            return (base + Decimal(self.extra_rxn)).quantize(Decimal("0.01"))
        return (base * (Decimal("1") + self.extra_percent / Decimal("100")) + Decimal(self.extra_rxn or 0)).quantize(Decimal("0.01"))

    def __str__(self):
        return f"{self.get_assay_type_display()} · {self.title} ({self.actual_day})"

    class Meta:
        app_label = "lab"
        verbose_name = "Постановка ПЦР / рестрикции"
        verbose_name_plural = "Постановки ПЦР, рестрикции и секвенирования"
        ordering = ["-actual_day", "-created_at"]


class AssayComponent(models.Model):
    class UnitMode(models.TextChoices):
        CONC_X = ("x", "x → x (буфер)")
        CONC_MM = ("mM", "mM → mM (MgCl2, dNTPs)")
        CONC_UM = ("uM", "µM → µM (праймеры)")
        ENZYME_U = ("U", "U/µL → U/rxn (полимераза/фермент)")
        WATER_BALANCE = ("water", "до объема MM (H2O)")
        FIXED_UL = ("fixed", "фиксированный объем µL")

    assay = models.ForeignKey(AssaySetup, on_delete=models.CASCADE, related_name="components", verbose_name="Постановка")
    position = models.PositiveSmallIntegerField("Порядок", default=10)
    name = models.CharField("Компонент ПЦР-смеси", max_length=160)
    reagent_hint = models.CharField("Марка / реагент (подсказка)", max_length=200, blank=True)
    lot = models.ForeignKey(Lot, on_delete=models.PROTECT, null=True, blank=True, verbose_name="Партия со склада")
    unit_mode = models.CharField("Режим расчёта", max_length=16, choices=UnitMode.choices, default=UnitMode.FIXED_UL)
    stock_conc = models.DecimalField("Исх. конц. [Stock]", max_digits=10, decimal_places=3, default=Decimal("0"))
    final_conc = models.DecimalField("Кон. конц. [Final]", max_digits=10, decimal_places=3, default=Decimal("0"))
    volume_per_rxn_ul = models.DecimalField(
        "На 1 rxn (µL)",
        max_digits=8,
        decimal_places=3,
        default=Decimal("0"),
    )

    @property
    def total_volume_ul(self):
        return (self.volume_per_rxn_ul * self.assay.total_reactions_with_extra).quantize(Decimal("0.01"))

    @property
    def per_tube_volume_ul(self):
        tubes = Decimal(self.assay.split_tubes or 1)
        return (self.total_volume_ul / tubes).quantize(Decimal("0.01"))

    def __str__(self):
        return f"{self.name}: {self.volume_per_rxn_ul} µL/rxn"

    class Meta:
        app_label = "lab"
        verbose_name = "Компонент мастер-микса"
        verbose_name_plural = "Компоненты мастер-микса"
        ordering = ["position", "pk"]
