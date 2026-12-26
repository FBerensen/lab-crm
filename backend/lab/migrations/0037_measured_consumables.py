from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('lab', '0036_consumable_estimate'),
    ]

    operations = [
        migrations.AlterField(
            model_name='taskmaterialplan',
            name='distribution',
            field=models.CharField(choices=[('share', 'По доле обработанных проб'), ('once', 'Остаток плана целиком')], default='share', help_text='Масса и объём учитываются до 4 знаков после запятой, штуки и упаковки целиком. Из плана вычитаются списания и другие заявки.', max_length=12, verbose_name='Расчёт расходников'),
        ),
    ]
