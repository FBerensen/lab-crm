import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('lab', '0033_natcenter_goals'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='NatCenterMonthlyReport',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('month', models.DateField(unique=True, verbose_name='Первый день отчётного месяца')),
                ('body', models.TextField(verbose_name='Содержание отчёта')),
                ('created_at', models.DateTimeField(auto_now_add=True, verbose_name='Сформирован')),
            ],
            options={
                'verbose_name': 'Ежемесячный отчёт Наццентра',
                'verbose_name_plural': 'Ежемесячные отчёты Наццентра',
                'ordering': ['-month'],
                'constraints': [models.CheckConstraint(condition=models.Q(('month__day', 1)), name='natcenter_report_first_day')],
            },
        ),
        migrations.CreateModel(
            name='NatCenterReportDelivery',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('read_at', models.DateTimeField(null=True, verbose_name='Прочитано')),
                ('sent_at', models.DateTimeField(null=True, verbose_name='Письмо отправлено')),
                ('failed_at', models.DateTimeField(null=True, verbose_name='Ошибка отправки')),
                ('claimed_at', models.DateTimeField(null=True, verbose_name='Начало отправки')),
                ('recipient', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='natcenter_inbox', to=settings.AUTH_USER_MODEL)),
                ('report', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='deliveries', to='lab.natcentermonthlyreport')),
            ],
            options={
                'verbose_name': 'Уведомление об отчёте Наццентра',
                'verbose_name_plural': 'Уведомления об отчётах Наццентра',
                'constraints': [models.UniqueConstraint(fields=('report', 'recipient'), name='natcenter_report_per_recipient')],
            },
        ),
    ]
