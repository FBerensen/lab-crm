import django.db.models.deletion
import uuid
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('lab', '0039_automatic_form_stock'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='PlantBatch',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('code', models.CharField(max_length=80)),
                ('code_key', models.CharField(editable=False, max_length=320, unique=True)),
                ('title', models.CharField(max_length=200)),
                ('date', models.DateField()),
                ('note', models.TextField(blank=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('search_text', models.TextField(editable=False)),
                ('created_by', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='+', to=settings.AUTH_USER_MODEL)),
                ('prepared_by', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='+', to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'verbose_name': 'Партия среды',
                'verbose_name_plural': 'Партии сред',
            },
        ),
        migrations.CreateModel(
            name='PlantCard',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('token', models.UUIDField(default=uuid.uuid4, editable=False, unique=True)),
                ('code', models.CharField(max_length=80)),
                ('code_key', models.CharField(editable=False, max_length=320, unique=True)),
                ('crop', models.CharField(max_length=160)),
                ('variety', models.CharField(blank=True, max_length=160)),
                ('catalogue', models.CharField(blank=True, max_length=160)),
                ('origin', models.CharField(blank=True, max_length=240)),
                ('date', models.DateField()),
                ('location', models.CharField(blank=True, max_length=240)),
                ('status', models.CharField(choices=[('registered', 'Зарегистрирован'), ('active', 'В работе'), ('review', 'На проверке'), ('transferred', 'Передан'), ('archived', 'В архиве')], db_index=True, default='active', max_length=16)),
                ('quantity', models.PositiveIntegerField()),
                ('note', models.TextField(blank=True)),
                ('revision', models.PositiveIntegerField(default=1)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('search_text', models.TextField(editable=False)),
                ('batch', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='cards', to='lab.plantbatch')),
                ('created_by', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='+', to=settings.AUTH_USER_MODEL)),
                ('owner', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='+', to=settings.AUTH_USER_MODEL)),
                ('parent', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='children', to='lab.plantcard')),
            ],
            options={
                'verbose_name': 'Паспорт МКР',
                'verbose_name_plural': 'Паспорта МКР',
            },
        ),
        migrations.CreateModel(
            name='PlantCost',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('date', models.DateField()),
                ('kind', models.CharField(choices=[('material', 'Расходники'), ('labor', 'Труд'), ('service', 'Услуги'), ('other', 'Прочее')], max_length=10)),
                ('title', models.CharField(max_length=240)),
                ('quantity', models.DecimalField(decimal_places=4, max_digits=16)),
                ('unit', models.CharField(max_length=20)),
                ('price', models.DecimalField(decimal_places=2, max_digits=12)),
                ('total', models.DecimalField(decimal_places=2, max_digits=24)),
                ('note', models.TextField(blank=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('actor', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='+', to=settings.AUTH_USER_MODEL)),
                ('batch', models.ForeignKey(null=True, on_delete=django.db.models.deletion.PROTECT, related_name='costs', to='lab.plantbatch')),
                ('card', models.ForeignKey(null=True, on_delete=django.db.models.deletion.PROTECT, related_name='costs', to='lab.plantcard')),
                ('movement', models.OneToOneField(null=True, on_delete=django.db.models.deletion.PROTECT, related_name='plant_cost', to='lab.movement')),
            ],
            options={
                'verbose_name': 'Затрата МКР',
                'verbose_name_plural': 'Затраты МКР',
            },
        ),
        migrations.CreateModel(
            name='PlantEvent',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('uid', models.UUIDField(default=uuid.uuid4, unique=True)),
                ('request_key', models.CharField(max_length=64)),
                ('at', models.DateTimeField(auto_now_add=True)),
                ('title', models.CharField(max_length=120)),
                ('comment', models.TextField(blank=True)),
                ('changes', models.JSONField(default=list)),
                ('actor', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='+', to=settings.AUTH_USER_MODEL)),
                ('batch', models.ForeignKey(null=True, on_delete=django.db.models.deletion.PROTECT, related_name='events', to='lab.plantbatch')),
                ('card', models.ForeignKey(null=True, on_delete=django.db.models.deletion.PROTECT, related_name='events', to='lab.plantcard')),
                ('cost', models.OneToOneField(null=True, on_delete=django.db.models.deletion.PROTECT, to='lab.plantcost')),
            ],
            options={
                'verbose_name': 'Запись истории МКР',
                'verbose_name_plural': 'История МКР',
            },
        ),
        migrations.AddConstraint(
            model_name='plantcost',
            constraint=models.CheckConstraint(condition=models.Q(models.Q(('batch__isnull', True), ('card__isnull', False)), models.Q(('batch__isnull', False), ('card__isnull', True)), _connector='OR'), name='plant_cost_one_target'),
        ),
        migrations.AddConstraint(
            model_name='plantcost',
            constraint=models.CheckConstraint(condition=models.Q(('price__gte', 0), ('quantity__gt', 0), ('total__gte', 0)), name='plant_cost_amounts'),
        ),
        migrations.AddConstraint(
            model_name='plantevent',
            constraint=models.CheckConstraint(condition=models.Q(models.Q(('batch__isnull', True), ('card__isnull', False)), models.Q(('batch__isnull', False), ('card__isnull', True)), _connector='OR'), name='plant_event_one_target'),
        ),
    ]
