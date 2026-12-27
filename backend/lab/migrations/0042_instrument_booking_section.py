from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('lab', '0041_plant_labels'),
    ]

    operations = [
        migrations.AddField(
            model_name='instrument',
            name='booking_section',
            field=models.CharField(blank=True, choices=[('pcr', 'ПЦР'), ('gels', 'Форезы'), ('extraction', 'Выделение'), ('other', 'Остальные')], default='', help_text='Оставьте пустым для автоматического выбора по типу прибора.', max_length=16, verbose_name='Раздел расписания'),
        ),
    ]
