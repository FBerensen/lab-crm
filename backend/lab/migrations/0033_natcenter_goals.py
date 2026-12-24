import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models
from django.utils import timezone


def initial_goal(apps, schema_editor):
    plans = apps.get_model("lab", "NatCenterAnnualGoal").objects.using(schema_editor.connection.alias)
    plans.create(year=timezone.localdate().year, target=1000)


class Migration(migrations.Migration):

    dependencies = [
        ('lab', '0032_laboratory_membership_and_work_dates'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='NatCenterAnnualGoal',
            fields=[
                ('year', models.PositiveSmallIntegerField(primary_key=True, serialize=False, verbose_name='Год')),
                ('target', models.PositiveIntegerField(verbose_name='План по образцам')),
                ('revision', models.PositiveIntegerField(default=0, editable=False)),
                ('updated_at', models.DateTimeField(editable=False, null=True)),
                ('updated_by', models.ForeignKey(editable=False, null=True, on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'verbose_name': 'Годовой план Наццентра',
                'verbose_name_plural': 'Годовые планы Наццентра',
            },
        ),
        migrations.CreateModel(
            name='NatCenterCropGoal',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('crop', models.CharField(max_length=120, verbose_name='Культура')),
                ('crop_key', models.CharField(editable=False, max_length=360)),
                ('target', models.PositiveIntegerField(verbose_name='План по культуре')),
                ('plan', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='crops', to='lab.natcenterannualgoal')),
            ],
            options={
                'verbose_name': 'План Наццентра по культуре',
                'verbose_name_plural': 'Планы Наццентра по культурам',
            },
        ),
        migrations.AddConstraint(
            model_name='natcenterannualgoal',
            constraint=models.CheckConstraint(condition=models.Q(('year__range', (2000, 2100))), name='natcenter_goal_year'),
        ),
        migrations.AddConstraint(
            model_name='natcenterannualgoal',
            constraint=models.CheckConstraint(condition=models.Q(('target__gt', 0)), name='natcenter_goal_positive'),
        ),
        migrations.AddConstraint(
            model_name='natcentercropgoal',
            constraint=models.UniqueConstraint(fields=('plan', 'crop_key'), name='natcenter_goal_crop_unique'),
        ),
        migrations.AddConstraint(
            model_name='natcentercropgoal',
            constraint=models.CheckConstraint(condition=models.Q(('target__gt', 0)), name='natcenter_crop_goal_positive'),
        ),
        migrations.RunPython(initial_goal, migrations.RunPython.noop),
    ]
