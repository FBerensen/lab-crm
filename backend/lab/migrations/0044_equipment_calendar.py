from django.conf import settings
from django.db import migrations, models


def analyzers(apps, schema_editor):
    devices = apps.get_model("lab", "Instrument").objects.using(schema_editor.connection.alias)
    has_licor = False
    for device in devices.all():
        code = (device.code + " " + device.name).casefold().replace("-", "").replace(" ", "")
        if "licor" in code:
            has_licor = True
        if "nanofor" in code or "нанофор" in code:
            devices.filter(pk=device.pk).update(service_required=True)
    if not has_licor:
        devices.create(name="LI-COR", code="LI-COR", kind="sequencer")


class Migration(migrations.Migration):
    dependencies = [
        ("lab", "0043_sample_preparation"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="instrument", name="service_required",
            field=models.BooleanField(default=False, verbose_name="Напоминать о регламентных работах каждые 14 дней"),
        ),
        migrations.AlterField(
            model_name="instrument", name="booking_section",
            field=models.CharField(blank=True, choices=[
                ("pcr", "ПЦР"), ("gels", "Гель-электрофорез"), ("extraction", "Выделение ДНК"),
                ("other", "Генетические анализаторы"),
            ], default="", help_text="Оставьте пустым для автоматического выбора по типу прибора.",
                max_length=16, verbose_name="Раздел расписания"),
        ),
        migrations.AlterField(
            model_name="instrument", name="kind",
            field=models.CharField(choices=[
                ("thermocycler", "Амплификатор (ПЦР)"),
                ("electrophoresis", "Камера фореза / источник питания"),
                ("sequencer", "Генетический анализатор"),
                ("autoclave", "Автоклав"),
                ("centrifuge", "Центрифуга"),
                ("nanodrop", "Спектрофотометр (NanoDrop / Qubit)"),
                ("other", "Другой прибор"),
            ], default="thermocycler", max_length=30, verbose_name="Тип прибора"),
        ),
        migrations.AddField(
            model_name="instrumentbooking", name="activity",
            field=models.CharField(blank=True, choices=[
                ("dna", "Выделение ДНК без очистки"), ("cleanup", "Очистка ДНК"),
                ("full", "Выделение ДНК (полный цикл)"), ("rna", "Выделение РНК"),
                ("fixation", "Фиксация материала"),
            ], default="", max_length=16, verbose_name="Вид работы"),
        ),
        migrations.AddField(
            model_name="instrumentbooking", name="checklist",
            field=models.JSONField(blank=True, default=list, verbose_name="Отметки наличия"),
        ),
        migrations.AlterField(
            model_name="instrumentbooking", name="instrument",
            field=models.ForeignKey(blank=True, null=True, on_delete=models.PROTECT, related_name="bookings",
                                    to="lab.instrument", verbose_name="Прибор"),
        ),
        migrations.AddConstraint(
            model_name="instrumentbooking", constraint=models.CheckConstraint(
                condition=models.Q(instrument__isnull=False, activity="") |
                          (models.Q(instrument__isnull=True) & ~models.Q(activity="")),
                name="booking_instrument_xor_activity",
            ),
        ),
        migrations.CreateModel(
            name="InstrumentService",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("performed_on", models.DateField(verbose_name="Дата выполнения")),
                ("recorded_at", models.DateTimeField(auto_now_add=True, verbose_name="Время отметки")),
                ("instrument", models.ForeignKey(on_delete=models.PROTECT, related_name="services",
                                                 to="lab.instrument", verbose_name="Прибор")),
                ("performed_by", models.ForeignKey(on_delete=models.PROTECT, to=settings.AUTH_USER_MODEL,
                                                   verbose_name="Сотрудник")),
            ],
            options={
                "verbose_name": "Регламентная работа", "verbose_name_plural": "Регламентные работы",
                "ordering": ["-performed_on", "-pk"],
                "constraints": [models.UniqueConstraint(fields=["instrument", "performed_on"],
                                                        name="service_once_per_day")],
            },
        ),
        migrations.RunPython(analyzers, migrations.RunPython.noop),
    ]
