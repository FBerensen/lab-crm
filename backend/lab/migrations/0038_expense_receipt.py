import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('lab', '0037_measured_consumables'),
    ]

    operations = [
        migrations.AddField(
            model_name='workexpenserequest',
            name='assay',
            field=models.OneToOneField(editable=False, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='work_expense', to='lab.assaysetup', verbose_name='Бланк'),
        ),
    ]
