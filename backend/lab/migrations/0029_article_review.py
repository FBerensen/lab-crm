import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('lab', '0028_sync_model_fields'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name='knowledgearticle',
            name='verified_at',
            field=models.DateTimeField(blank=True, editable=False, null=True, verbose_name='Дата проверки'),
        ),
        migrations.AddField(
            model_name='knowledgearticle',
            name='verified_by',
            field=models.ForeignKey(blank=True, editable=False, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='verified_knowledge_articles', to=settings.AUTH_USER_MODEL, verbose_name='Проверил'),
        ),
    ]
