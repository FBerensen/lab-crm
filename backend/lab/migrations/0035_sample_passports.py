import django.db.models.deletion
import django.utils.timezone
import samples.record_models
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('lab', '0034_natcenter_monthly_report'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='SampleCustody',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('revision', models.PositiveIntegerField()),
                ('action', models.CharField(choices=[('move', 'Перемещение'), ('issue', 'Выдача'), ('return', 'Возврат')], max_length=8)),
                ('day', models.DateField(default=django.utils.timezone.localdate)),
                ('source_name', models.CharField(blank=True, max_length=240)),
                ('target_name', models.CharField(blank=True, max_length=240)),
                ('comment', models.CharField(blank=True, max_length=500)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('actor', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='+', to=settings.AUTH_USER_MODEL)),
                ('recipient', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='+', to=settings.AUTH_USER_MODEL)),
                ('sample', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='custody_events', to='lab.sample')),
            ],
            options={
                'verbose_name': 'Движение образца',
                'verbose_name_plural': 'Движения образцов',
                'ordering': ['-revision'],
                'constraints': [models.UniqueConstraint(fields=('sample', 'revision'), name='sample_custody_revision'), models.CheckConstraint(condition=models.Q(models.Q(('action', 'issue'), ('recipient__isnull', False), ('target_name', '')), models.Q(('action', 'return'), ('recipient__isnull', False), models.Q(('target_name', ''), _negated=True)), models.Q(('action', 'move'), ('recipient__isnull', True), models.Q(('target_name', ''), _negated=True)), _connector='OR'), name='sample_custody_direction')],
            },
        ),
        migrations.CreateModel(
            name='SampleRecord',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('text', models.TextField(max_length=4000, verbose_name='Заключение')),
                ('file', models.FileField(blank=True, max_length=160, upload_to=samples.record_models.record_file, verbose_name='Вложение')),
                ('original_name', models.CharField(blank=True, editable=False, max_length=255)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('state', models.CharField(choices=[('pending', 'На рассмотрении'), ('returned', 'Возвращено'), ('current', 'Утверждено'), ('archived', 'В архиве')], default='pending', editable=False, max_length=12)),
                ('reviewed_at', models.DateTimeField(editable=False, null=True)),
                ('comment', models.CharField(blank=True, editable=False, max_length=500, verbose_name='Комментарий руководителя')),
                ('author', models.ForeignKey(editable=False, on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL)),
                ('reviewer', models.ForeignKey(editable=False, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='reviewed_sample_records', to=settings.AUTH_USER_MODEL)),
                ('sample', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='records', to='lab.sample')),
            ],
            options={
                'verbose_name': 'Заключение по образцу',
                'verbose_name_plural': 'Заключения по образцам',
                'ordering': ['-pk'],
                'indexes': [models.Index(fields=['sample', '-id'], name='sample_record_history')],
                'constraints': [models.UniqueConstraint(condition=models.Q(('state', 'current')), fields=('sample',), name='sample_record_current'), models.CheckConstraint(condition=models.Q(models.Q(('reviewed_at__isnull', True), ('reviewer__isnull', True), ('state', 'pending')), models.Q(('reviewed_at__isnull', False), ('reviewer__isnull', False), ('state__in', ['current', 'returned', 'archived'])), _connector='OR'), name='sample_record_decision')],
            },
        ),
    ]
