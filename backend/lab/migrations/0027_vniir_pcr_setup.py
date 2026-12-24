from decimal import Decimal
import django.core.validators
from django.db import migrations, models


def seed_vniir_thermocyclers(apps, schema_editor):
    db = schema_editor.connection.alias
    Instrument = apps.get_model("lab", "Instrument")
    cyclers = [
        ("Eppendorf", "EPP-OLD", "ПЦР-комната", "thermocycler", "cols_1_12", "Eppendorf Mastercycler (градиент по колонкам 1 → 12)"),
        ("Eppendorf new", "EPP-NEW", "ПЦР-комната", "thermocycler", "cols_1_12", "Eppendorf Mastercycler new (градиент по колонкам 1 → 12)"),
        ("Eppendorf new left", "EPP-NEW-L", "ПЦР-комната", "thermocycler", "cols_1_12", "Eppendorf Mastercycler new left (градиент по колонкам 1 → 12)"),
        ("Perkin Elmer", "PE-1", "ПЦР-комната", "thermocycler", "none", "Perkin Elmer амплификатор"),
        ("C1000-1", "C1000-1", "ПЦР-комната", "thermocycler", "rows_a_h", "Bio-Rad C1000 Touch #1 (градиент по рядам A → H)"),
        ("C1000-2", "C1000-2", "ПЦР-комната", "thermocycler", "rows_a_h", "Bio-Rad C1000 Touch #2 (градиент по рядам A → H)"),
        ("Тетрада", "TETRAD-1", "ПЦР-комната", "thermocycler", "rows_a_h", "Bio-Rad DNA Engine Tetrad"),
    ]
    for name, code, room, kind, grad, notes in cyclers:
        Instrument.objects.using(db).update_or_create(
            code=code,
            defaults={"name": name, "room": room, "kind": kind, "gradient_axis": grad, "notes": notes},
        )


class Migration(migrations.Migration):

    dependencies = [
        ("lab", "0026_seed_lims_defaults"),
    ]

    operations = [
        migrations.AddField(
            model_name="assaysetup",
            name="protocol_preset",
            field=models.CharField(blank=True, max_length=160, verbose_name="Протокол ВНИИР (пресет)"),
        ),
        migrations.AddField(
            model_name="assaysetup",
            name="blocks_json",
            field=models.JSONField(blank=True, default=list, help_text='Например: [{"plate": "Планшет 1", "strips": "1--12", "rxn": 96}]', verbose_name="Блоки образцов (планшет / ряды / реакций)"),
        ),
        migrations.AddField(
            model_name="assaysetup",
            name="extra_rxn",
            field=models.PositiveIntegerField(default=8, verbose_name="Запас на пипетирование (rxn)"),
        ),
        migrations.AddField(
            model_name="assaysetup",
            name="dna_conc_ng_ul",
            field=models.DecimalField(decimal_places=2, default=Decimal("10.00"), max_digits=7, verbose_name="Исх. концентрация ДНК, ng/µL"),
        ),
        migrations.AddField(
            model_name="assaysetup",
            name="split_tubes",
            field=models.PositiveSmallIntegerField(default=2, validators=[django.core.validators.MinValueValidator(1)], verbose_name="Делить Mastermix на пробирки"),
        ),
        migrations.AddField(
            model_name="assaysetup",
            name="primer_3_seq",
            field=models.CharField(blank=True, max_length=160, verbose_name="Праймер 3 (обратный R2 / 3-й праймер)"),
        ),
        migrations.AddField(
            model_name="assaysetup",
            name="primer_4_seq",
            field=models.CharField(blank=True, max_length=160, verbose_name="Праймер 4 (доп. мультиплекс)"),
        ),
        migrations.AddField(
            model_name="assaysetup",
            name="program_1",
            field=models.CharField(blank=True, max_length=120, verbose_name="Программа амплификации 1"),
        ),
        migrations.AddField(
            model_name="assaysetup",
            name="program_2",
            field=models.CharField(blank=True, max_length=120, verbose_name="Программа амплификации 2"),
        ),
        migrations.AddField(
            model_name="assaycomponent",
            name="reagent_hint",
            field=models.CharField(blank=True, max_length=200, verbose_name="Марка / реагент (подсказка)"),
        ),
        migrations.AddField(
            model_name="assaycomponent",
            name="unit_mode",
            field=models.CharField(choices=[("x", "x → x (буфер)"), ("mM", "mM → mM (MgCl2, dNTPs)"), ("uM", "µM → µM (праймеры)"), ("U", "U/µL → U/rxn (полимераза/фермент)"), ("water", "до объема MM (H2O)"), ("fixed", "фиксированный объем µL")], default="fixed", max_length=16, verbose_name="Режим расчёта"),
        ),
        migrations.AddField(
            model_name="assaycomponent",
            name="stock_conc",
            field=models.DecimalField(decimal_places=3, default=Decimal("0"), max_digits=10, verbose_name="Исх. конц. [Stock]"),
        ),
        migrations.AddField(
            model_name="assaycomponent",
            name="final_conc",
            field=models.DecimalField(decimal_places=3, default=Decimal("0"), max_digits=10, verbose_name="Кон. конц. [Final]"),
        ),
        migrations.AlterField(
            model_name="assaycomponent",
            name="volume_per_rxn_ul",
            field=models.DecimalField(decimal_places=3, default=Decimal("0"), max_digits=8, verbose_name="На 1 rxn (µL)"),
        ),
        migrations.RunPython(seed_vniir_thermocyclers, migrations.RunPython.noop),
    ]
