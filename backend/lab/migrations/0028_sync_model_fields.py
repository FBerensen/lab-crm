import django.core.validators
from decimal import Decimal
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('lab', '0027_vniir_pcr_setup'),
    ]

    operations = [
        migrations.AlterField(
            model_name='assaycomponent',
            name='name',
            field=models.CharField(max_length=160, verbose_name='Компонент ПЦР-смеси'),
        ),
        migrations.AlterField(
            model_name='assaysetup',
            name='controls_count',
            field=models.PositiveIntegerField(default=0, verbose_name='Количество контролей (+ / -)'),
        ),
        migrations.AlterField(
            model_name='assaysetup',
            name='dna_volume_ul',
            field=models.DecimalField(decimal_places=2, default=Decimal('4.00'), max_digits=6, verbose_name='Объем ДНК-матрицы на 1 rxn, µL'),
        ),
        migrations.AlterField(
            model_name='assaysetup',
            name='extra_percent',
            field=models.DecimalField(decimal_places=2, default=Decimal('0.00'), max_digits=5, validators=[django.core.validators.MinValueValidator(Decimal('0')), django.core.validators.MaxValueValidator(Decimal('50'))], verbose_name='Запас мастер-микса, % (если не задан в rxn)'),
        ),
        migrations.AlterField(
            model_name='assaysetup',
            name='forward_primer_seq',
            field=models.CharField(blank=True, max_length=160, verbose_name='Праймер 1 (прямой F)'),
        ),
        migrations.AlterField(
            model_name='assaysetup',
            name='program_notes',
            field=models.TextField(blank=True, verbose_name='Примечания (Remarks) / условия'),
        ),
        migrations.AlterField(
            model_name='assaysetup',
            name='reaction_volume_ul',
            field=models.DecimalField(decimal_places=2, default=Decimal('20.00'), max_digits=6, verbose_name='Конечный объем 1 реакции, µL'),
        ),
        migrations.AlterField(
            model_name='assaysetup',
            name='reverse_primer_seq',
            field=models.CharField(blank=True, max_length=160, verbose_name='Праймер 2 (обратный R1)'),
        ),
        migrations.AlterField(
            model_name='assaysetup',
            name='samples_count',
            field=models.PositiveIntegerField(default=96, validators=[django.core.validators.MinValueValidator(1)], verbose_name='Количество проб (N)'),
        ),
    ]
