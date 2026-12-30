import django.db.models.deletion
import electrophoresis.models
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('lab', '0044_equipment_calendar'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='GelPhoto',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('block_revision', models.PositiveBigIntegerField(blank=True, null=True)),
                ('block_name', models.CharField(blank=True, max_length=160)),
                ('file', models.FileField(upload_to=electrophoresis.models.photo_path)),
                ('content_type', models.CharField(max_length=16)),
                ('size', models.PositiveIntegerField()),
                ('digest', models.CharField(max_length=64)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
            ],
            options={
                'verbose_name': 'Фотография геля',
                'verbose_name_plural': 'Фотографии гелей',
                'ordering': ['-pk'],
            },
        ),
        migrations.AddField(
            model_name='gelphoto',
            name='author',
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL),
        ),
        migrations.AddField(
            model_name='gelphoto',
            name='block',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, to='lab.sourceblock'),
        ),
        migrations.AddField(
            model_name='gelphoto',
            name='gel',
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='photos', to='lab.electrophoresisgel'),
        ),
        migrations.AddConstraint(
            model_name='gelphoto',
            constraint=models.UniqueConstraint(fields=('gel', 'digest'), name='unique_gel_photo_digest'),
        ),
    ]
