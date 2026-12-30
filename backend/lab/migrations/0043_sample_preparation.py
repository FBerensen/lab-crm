import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


def create_scope_group(apps, schema_editor):
    groups = apps.get_model("auth", "Group").objects.using(schema_editor.connection.alias)
    groups.get_or_create(name="Каталог — только свои пробы")


class Migration(migrations.Migration):
    dependencies = [
        ("lab", "0042_instrument_booking_section"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="SamplePreparation",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("extraction_method", models.CharField(blank=True, max_length=160, verbose_name="Метод выделения ДНК")),
                ("extracted_on", models.DateField(blank=True, null=True, verbose_name="Дата выделения ДНК")),
                ("rnase", models.BooleanField(blank=True, null=True, verbose_name="Очистка РНКазой")),
                ("solvent", models.CharField(blank=True, max_length=160, verbose_name="Растворитель")),
                ("revision", models.PositiveIntegerField(default=0, editable=False)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("sample", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE,
                                                related_name="preparation", to="lab.sample")),
                ("updated_by", models.ForeignKey(editable=False, on_delete=django.db.models.deletion.PROTECT,
                                                 to=settings.AUTH_USER_MODEL)),
            ],
            options={
                "verbose_name": "Данные пробы",
                "verbose_name_plural": "Данные проб",
                "permissions": [("view_all_passports", "Просмотр всех проб в каталоге")],
            },
        ),
        migrations.RunPython(create_scope_group, migrations.RunPython.noop),
    ]
