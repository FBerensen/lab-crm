import django.db.models.deletion
import django.utils.timezone
from django.conf import settings
from django.db import migrations, models
from django.db.models.functions import TruncDate


def initial_laboratory_and_dates(apps, schema_editor):
    db = schema_editor.connection.alias
    apps.get_model("lab", "Laboratory").objects.using(db).get_or_create(
        name="Молекулярной селекции и ДНК паспортизации",
    )
    events = apps.get_model("lab", "NatCenterStageEvent").objects.using(db)
    events.update(worked_on=TruncDate("recorded_at", tzinfo=django.utils.timezone.get_default_timezone()))


class Migration(migrations.Migration):

    dependencies = [
        ('lab', '0031_natcenter_tracking'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='Laboratory',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('name', models.CharField(max_length=180, unique=True, verbose_name='Название лаборатории')),
                ('registration_open', models.BooleanField(default=True, help_text='Если снять флажок, лаборатория исчезнет из формы регистрации. Текущий состав сохранится.', verbose_name='Открыта для регистрации')),
            ],
            options={
                'verbose_name': 'Лаборатория',
                'verbose_name_plural': 'Лаборатории',
                'ordering': ['name'],
            },
        ),
        migrations.AddField(
            model_name='natcenterstageevent',
            name='worked_on',
            field=models.DateField(db_index=True, default=django.utils.timezone.localdate, verbose_name='Дата работы'),
        ),
        migrations.CreateModel(
            name='LaboratoryMembership',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('pending', models.BooleanField(default=False, verbose_name='Ожидает подтверждения')),
                ('laboratory', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='memberships', to='lab.laboratory', verbose_name='Лаборатория')),
                ('user', models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name='lab_membership', to=settings.AUTH_USER_MODEL, verbose_name='Сотрудник')),
            ],
            options={
                'verbose_name': 'Лаборатория сотрудника',
                'verbose_name_plural': 'Состав лабораторий',
            },
        ),
        migrations.RunPython(initial_laboratory_and_dates, migrations.RunPython.noop),
    ]
