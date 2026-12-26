from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('lab', '0035_sample_passports'),
    ]

    operations = [
        migrations.AddField(
            model_name='taskmaterialplan',
            name='distribution',
            field=models.CharField(choices=[('share', 'По доле обработанных проб'), ('once', 'Остаток плана целиком')], default='share', help_text='Для штук и упаковок. Уже списанное и другие заявки вычитаются из доступного плана.', max_length=12, verbose_name='Расчёт расходников'),
        ),
        migrations.AddField(
            model_name='workexpenserequest',
            name='estimate',
            field=models.JSONField(editable=False, null=True, verbose_name='Расчёт расходников при сохранении факта'),
        ),
    ]
