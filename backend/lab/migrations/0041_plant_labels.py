import django.db.models.deletion
import uuid
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('lab', '0040_microplants'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='PlantLabelRun',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('uid', models.UUIDField(editable=False)),
                ('position', models.PositiveSmallIntegerField(default=0)),
                ('revision', models.PositiveIntegerField()),
                ('count', models.PositiveSmallIntegerField()),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('actor', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='+', to=settings.AUTH_USER_MODEL)),
                ('card', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='label_runs', to='lab.plantcard')),
            ],
            options={
                'verbose_name': 'Выпуск этикеток МКР',
            },
        ),
        migrations.CreateModel(
            name='PlantLabel',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('token', models.UUIDField(default=uuid.uuid4, editable=False, unique=True)),
                ('run', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='labels', to='lab.plantlabelrun')),
            ],
            options={
                'verbose_name': 'Этикетка МКР',
            },
        ),
        migrations.AddConstraint(
            model_name='plantlabelrun',
            constraint=models.CheckConstraint(condition=models.Q(('count__gte', 1), ('count__lte', 50)), name='plant_label_run_size'),
        ),
        migrations.AddConstraint(
            model_name='plantlabelrun',
            constraint=models.UniqueConstraint(fields=('uid', 'position'), name='plant_print_position'),
        ),
        migrations.AddConstraint(
            model_name='plantlabelrun',
            constraint=models.UniqueConstraint(fields=('uid', 'card'), name='plant_print_card'),
        ),
    ]
