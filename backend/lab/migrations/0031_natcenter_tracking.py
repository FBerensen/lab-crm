import django.db.models.deletion
import django.utils.timezone
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('lab', '0030_marker_documents'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='NatCenterStageEvent',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('stage', models.CharField(choices=[('germination', 'Проращивание'), ('fixation', 'Фиксация'), ('extraction', 'Выделение ДНК'), ('measurement', 'Концентрация')], max_length=16)),
                ('status', models.CharField(choices=[('pending', 'Нет отметки'), ('done', 'Выполнено'), ('failed', 'Не удалось')], max_length=10)),
                ('actor_participated', models.BooleanField(default=True)),
                ('recorded_at', models.DateTimeField(auto_now_add=True)),
                ('comment', models.CharField(blank=True, max_length=500)),
                ('concentration', models.DecimalField(decimal_places=2, max_digits=9, null=True)),
                ('current', models.BooleanField(default=True)),
            ],
            options={
                'ordering': ['-pk'],
            },
        ),
        migrations.CreateModel(
            name='NatCenterWorkTotal',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('request_id', models.UUIDField(editable=False, unique=True)),
                ('stage', models.CharField(choices=[('germination', 'Проращивание'), ('fixation', 'Фиксация'), ('extraction', 'Выделение ДНК'), ('measurement', 'Концентрация')], max_length=16)),
                ('quantity', models.PositiveIntegerField()),
                ('worked_on', models.DateField(db_index=True)),
                ('comment', models.CharField(blank=True, max_length=500)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('removed_at', models.DateTimeField(null=True)),
            ],
            options={
                'ordering': ['-worked_on', '-pk'],
            },
        ),
        migrations.AddField(
            model_name='natcenterbatch',
            name='intake_code',
            field=models.CharField(blank=True, editable=False, max_length=120, verbose_name='Код при регистрации'),
        ),
        migrations.AddField(
            model_name='natcenterbatch',
            name='intake_key',
            field=models.CharField(editable=False, max_length=360, null=True, unique=True),
        ),
        migrations.AddField(
            model_name='natcenterbatch',
            name='registered_by',
            field=models.ForeignKey(editable=False, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='natcenter_registrations', to=settings.AUTH_USER_MODEL, verbose_name='Зарегистрировал'),
        ),
        migrations.AddField(
            model_name='natcenterbatch',
            name='revision',
            field=models.PositiveIntegerField(default=0, editable=False),
        ),
        migrations.AddField(
            model_name='natcenterbatch',
            name='verified_at',
            field=models.DateTimeField(editable=False, null=True, verbose_name='Дата сверки'),
        ),
        migrations.AddField(
            model_name='natcenterbatch',
            name='verified_by',
            field=models.ForeignKey(editable=False, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='natcenter_verifications', to=settings.AUTH_USER_MODEL, verbose_name='Сверил номер'),
        ),
        migrations.AlterField(
            model_name='natcenterbatch',
            name='extracted_by',
            field=models.ForeignKey(null=True, on_delete=django.db.models.deletion.PROTECT, related_name='natcenter_extractions', to=settings.AUTH_USER_MODEL, verbose_name='Кто выделял'),
        ),
        migrations.AlterField(
            model_name='natcenterbatch',
            name='extracted_on',
            field=models.DateField(default=django.utils.timezone.localdate, null=True, verbose_name='Дата выделения'),
        ),
        migrations.AlterField(
            model_name='natcenterbatch',
            name='extraction_method',
            field=models.CharField(blank=True, default='CTAB', max_length=160, verbose_name='Метод выделения ДНК'),
        ),
        migrations.AlterField(
            model_name='natcenterbatch',
            name='sample',
            field=models.ForeignKey(null=True, on_delete=django.db.models.deletion.PROTECT, related_name='natcenter_records', to='lab.sample', verbose_name='Образец / Проба'),
        ),
        migrations.CreateModel(
            name='NatCenterAccession',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('crop', models.CharField(max_length=120, verbose_name='Культура')),
                ('crop_key', models.CharField(editable=False, max_length=360)),
                ('catalog_number', models.CharField(max_length=80, verbose_name='№ кат. ВИР')),
                ('variety', models.CharField(max_length=200, verbose_name='Сорт')),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('created_by', models.ForeignKey(editable=False, on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'verbose_name': 'Запись справочника ВИР',
                'verbose_name_plural': 'Справочник ВИР',
            },
        ),
        migrations.AddField(
            model_name='natcenterbatch',
            name='accession',
            field=models.ForeignKey(editable=False, null=True, on_delete=django.db.models.deletion.PROTECT, to='lab.natcenteraccession', verbose_name='Сорт по каталогу ВИР'),
        ),
        migrations.AddConstraint(
            model_name='natcenterbatch',
            constraint=models.CheckConstraint(condition=models.Q(('sample__isnull', False), models.Q(('intake_code', ''), _negated=True), _connector='OR'), name='natcenter_has_sample_code'),
        ),
        migrations.AddConstraint(
            model_name='natcenterbatch',
            constraint=models.CheckConstraint(condition=models.Q(models.Q(('extracted_by__isnull', True), ('extracted_on__isnull', True)), models.Q(('extracted_by__isnull', False), ('extracted_on__isnull', False)), _connector='OR'), name='natcenter_extraction_has_actor_and_date'),
        ),
        migrations.AddField(
            model_name='natcenterstageevent',
            name='actor',
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='natcenter_events', to=settings.AUTH_USER_MODEL),
        ),
        migrations.AddField(
            model_name='natcenterstageevent',
            name='batch',
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='events', to='lab.natcenterbatch'),
        ),
        migrations.AddField(
            model_name='natcenterstageevent',
            name='teammates',
            field=models.ManyToManyField(blank=True, related_name='natcenter_team_events', to=settings.AUTH_USER_MODEL),
        ),
        migrations.AddField(
            model_name='natcenterworktotal',
            name='actor',
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='natcenter_reports', to=settings.AUTH_USER_MODEL),
        ),
        migrations.AddField(
            model_name='natcenterworktotal',
            name='participants',
            field=models.ManyToManyField(related_name='natcenter_work_totals', to=settings.AUTH_USER_MODEL),
        ),
        migrations.AddField(
            model_name='natcenterworktotal',
            name='removed_by',
            field=models.ForeignKey(null=True, on_delete=django.db.models.deletion.PROTECT, related_name='natcenter_removed_totals', to=settings.AUTH_USER_MODEL),
        ),
        migrations.AddConstraint(
            model_name='natcenteraccession',
            constraint=models.UniqueConstraint(fields=('crop_key', 'catalog_number'), name='natcenter_catalog_per_crop'),
        ),
        migrations.AddConstraint(
            model_name='natcenterstageevent',
            constraint=models.UniqueConstraint(condition=models.Q(('current', True)), fields=('batch', 'stage'), name='natcenter_one_current_stage'),
        ),
        migrations.AddConstraint(
            model_name='natcenterstageevent',
            constraint=models.CheckConstraint(condition=models.Q(('concentration__isnull', True), models.Q(('concentration__gte', 0), ('stage', 'measurement'), ('status', 'done')), _connector='OR'), name='natcenter_measurement_value'),
        ),
        migrations.AddConstraint(
            model_name='natcenterworktotal',
            constraint=models.CheckConstraint(condition=models.Q(('quantity__gte', 1), ('quantity__lte', 1000000)), name='natcenter_total_bounds'),
        ),
    ]
