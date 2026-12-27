import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('lab', '0038_expense_receipt'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name='workexpenserequest',
            name='receipt_uid',
            field=models.UUIDField(editable=False, null=True, unique=True, verbose_name='Идентификатор списания по бланку'),
        ),
        migrations.CreateModel(
            name='FormStockLink',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('label', models.CharField(max_length=160)),
                ('actor', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to=settings.AUTH_USER_MODEL)),
                ('lot', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to='lab.lot')),
            ],
            options={
                'constraints': [models.UniqueConstraint(fields=('actor', 'label'), name='unique_actor_form_stock_label')],
            },
        ),
    ]
