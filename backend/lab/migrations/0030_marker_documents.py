import django.db.models.deletion
import registry.models
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('lab', '0029_article_review'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='MarkerDocument',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('marker', models.CharField(max_length=80, verbose_name='Маркер')),
                ('kind', models.CharField(choices=[('pcr', 'ПЦР'), ('restriction', 'Рестрикция'), ('sequencing', 'Секвенирование'), ('fragment', 'Фрагментный анализ')], max_length=20, verbose_name='Направление')),
                ('version', models.CharField(max_length=40, verbose_name='Версия')),
                ('title', models.CharField(max_length=200, verbose_name='Название документа')),
                ('paper_ref', models.CharField(blank=True, max_length=120, verbose_name='Номер бумажного экземпляра')),
                ('file', models.FileField(upload_to=registry.models.author_folder, verbose_name='Файл')),
                ('original_name', models.CharField(editable=False, max_length=255)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('state', models.CharField(choices=[('draft', 'На рассмотрении'), ('current', 'Апробирован'), ('archived', 'В архиве')], default='draft', editable=False, max_length=12)),
                ('reviewed_at', models.DateTimeField(editable=False, null=True)),
                ('author', models.ForeignKey(editable=False, on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL)),
                ('reviewer', models.ForeignKey(editable=False, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='reviewed_marker_documents', to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'verbose_name': 'Документ маркера',
                'verbose_name_plural': 'Документы маркеров',
                'ordering': ['marker', 'kind', '-created_at', '-pk'],
                'constraints': [models.UniqueConstraint(fields=('marker', 'kind', 'version'), name='unique_marker_revision'), models.UniqueConstraint(condition=models.Q(('state', 'current')), fields=('marker', 'kind'), name='one_current_marker_document'), models.CheckConstraint(condition=models.Q(models.Q(('state', 'current'), _negated=True), models.Q(('reviewed_at__isnull', False), ('reviewer__isnull', False)), _connector='OR'), name='marker_current_requires_review')],
            },
        ),
    ]
