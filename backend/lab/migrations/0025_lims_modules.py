from decimal import Decimal
import django.core.validators
import django.db.models.deletion
import django.utils.timezone
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("lab", "0024_electrophoresis"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="Instrument",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(max_length=160, verbose_name="Название прибора")),
                ("code", models.CharField(max_length=60, unique=True, verbose_name="Инвентарный / короткий код")),
                ("room", models.CharField(blank=True, max_length=80, verbose_name="Комната / помещение")),
                ("kind", models.CharField(choices=[("thermocycler", "Амплификатор (ПЦР)"), ("electrophoresis", "Камера фореза / источник питания"), ("sequencer", "Секвенатор / Фрагментник (Нанофор 05)"), ("autoclave", "Автоклав"), ("centrifuge", "Центрифуга"), ("nanodrop", "Спектрофотометр (NanoDrop / Qubit)"), ("other", "Другой прибор")], default="thermocycler", max_length=30, verbose_name="Тип прибора")),
                ("gradient_axis", models.CharField(choices=[("none", "Без градиента"), ("rows_a_h", "Ряды A→H (Bio-Rad C1000, 8 зон)"), ("cols_1_12", "Колонки 1→12 (Eppendorf Mastercycler, 12 зон)")], default="none", max_length=20, verbose_name="Схема градиента")),
                ("status", models.CharField(choices=[("active", "Исправен и доступен"), ("maintenance", "На техобслуживании (ТО)"), ("broken", "Неисправен")], default="active", max_length=20, verbose_name="Статус")),
                ("notes", models.TextField(blank=True, verbose_name="Особенности / настройки")),
            ],
            options={
                "verbose_name": "Прибор",
                "verbose_name_plural": "Приборы лаборатории",
                "ordering": ["kind", "name"],
            },
        ),
        migrations.CreateModel(
            name="InstrumentBooking",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("start_time", models.DateTimeField(verbose_name="Начало")),
                ("end_time", models.DateTimeField(verbose_name="Окончание")),
                ("purpose", models.CharField(max_length=240, verbose_name="Цель / программа / комментарий")),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="Создано")),
                ("instrument", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="bookings", to="lab.instrument", verbose_name="Прибор")),
                ("task", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="instrument_bookings", to="lab.task", verbose_name="Задача")),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="instrument_bookings", to=settings.AUTH_USER_MODEL, verbose_name="Сотрудник")),
            ],
            options={
                "verbose_name": "Запись на прибор",
                "verbose_name_plural": "Журнал записи на приборы",
                "ordering": ["-start_time"],
                "constraints": [
                    models.CheckConstraint(condition=models.Q(("end_time__gt", models.F("start_time"))), name="booking_end_after_start"),
                ],
            },
        ),
        migrations.CreateModel(
            name="AssaySetup",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="Когда внесено")),
                ("actual_day", models.DateField(default=django.utils.timezone.localdate, verbose_name="Дата выполнения")),
                ("assay_type", models.CharField(choices=[("pcr", "ПЦР (Амплификация)"), ("restriction", "Рестрикция (CAPS / ферментативный гидролиз)"), ("sanger", "Секвенирование по Сэнгеру"), ("fragment", "Фрагментный анализ (Нанофор 05)")], default="pcr", max_length=20, verbose_name="Тип постановки")),
                ("title", models.CharField(max_length=240, verbose_name="Название постановки / маркер / ген")),
                ("samples_count", models.PositiveIntegerField(default=16, validators=[django.core.validators.MinValueValidator(1)], verbose_name="Количество проб (N)")),
                ("controls_count", models.PositiveIntegerField(default=2, verbose_name="Количество контролей (+ / -)")),
                ("extra_percent", models.DecimalField(decimal_places=2, default=Decimal("10.00"), max_digits=5, validators=[django.core.validators.MinValueValidator(Decimal("0")), django.core.validators.MaxValueValidator(Decimal("50"))], verbose_name="Запас мастер-микса, %")),
                ("reaction_volume_ul", models.DecimalField(decimal_places=2, default=Decimal("25.00"), max_digits=6, verbose_name="Объём 1 реакции, мкл")),
                ("dna_volume_ul", models.DecimalField(decimal_places=2, default=Decimal("2.00"), max_digits=6, verbose_name="Объём матрицы (ДНК / ампликон), мкл")),
                ("forward_primer_seq", models.CharField(blank=True, max_length=120, verbose_name="Праймер F (5'→3')")),
                ("reverse_primer_seq", models.CharField(blank=True, max_length=120, verbose_name="Праймер R (5'→3')")),
                ("polymerase_kind", models.CharField(choices=[("taq", "Стандартная Taq"), ("q5", "Q5 High-Fidelity"), ("phusion", "Phusion"), ("restriction", "Рестриктаза")], default="taq", max_length=20, verbose_name="Полимераза / Буфер")),
                ("annealing_temp_c", models.DecimalField(blank=True, decimal_places=2, max_digits=5, null=True, verbose_name="Температура отжига (Ta), °C")),
                ("gradient_min_c", models.DecimalField(blank=True, decimal_places=2, max_digits=5, null=True, verbose_name="Градиент: мин °C")),
                ("gradient_max_c", models.DecimalField(blank=True, decimal_places=2, max_digits=5, null=True, verbose_name="Градиент: макс °C")),
                ("program_notes", models.TextField(blank=True, verbose_name="Программа амплификатора / условия инкубации")),
                ("journal_file_path", models.CharField(blank=True, editable=False, max_length=500, verbose_name="Дубль в папке автора (путь к файлу)")),
                ("actor", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL, verbose_name="Кто внёс запись")),
                ("instrument", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="assay_setups", to="lab.instrument", verbose_name="Амплификатор / Прибор")),
                ("task", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="assay_setups", to="lab.task", verbose_name="Задача")),
            ],
            options={
                "verbose_name": "Постановка ПЦР / рестрикции",
                "verbose_name_plural": "Постановки ПЦР, рестрикции и секвенирования",
                "ordering": ["-actual_day", "-created_at"],
            },
        ),
        migrations.CreateModel(
            name="AssayComponent",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("position", models.PositiveSmallIntegerField(default=10, verbose_name="Порядок")),
                ("name", models.CharField(max_length=160, verbose_name="Компонент (буфер, dNTP, праймер, фермент, H2O)")),
                ("volume_per_rxn_ul", models.DecimalField(decimal_places=3, max_digits=8, validators=[django.core.validators.MinValueValidator(Decimal("0.001"))], verbose_name="На 1 реакцию, мкл")),
                ("assay", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="components", to="lab.assaysetup", verbose_name="Постановка")),
                ("lot", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, to="lab.lot", verbose_name="Партия со склада")),
            ],
            options={
                "verbose_name": "Компонент мастер-микса",
                "verbose_name_plural": "Компоненты мастер-микса",
                "ordering": ["position", "pk"],
            },
        ),
        migrations.CreateModel(
            name="NatCenterBatch",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("crop", models.CharField(db_index=True, max_length=120, verbose_name="Культура (например, Пшеница, Ячмень, Картофель)")),
                ("extraction_method", models.CharField(default="CTAB", max_length=160, verbose_name="Метод выделения ДНК")),
                ("extracted_on", models.DateField(default=django.utils.timezone.localdate, verbose_name="Дата выделения")),
                ("concentration_ng_ul", models.DecimalField(blank=True, decimal_places=2, max_digits=9, null=True, validators=[django.core.validators.MinValueValidator(Decimal("0"))], verbose_name="Концентрация ДНК, нг/мкл")),
                ("ratio_260_280", models.DecimalField(blank=True, decimal_places=2, max_digits=5, null=True, verbose_name="A260/A280 (чистота белки)")),
                ("ratio_260_230", models.DecimalField(blank=True, decimal_places=2, max_digits=5, null=True, verbose_name="A260/A230 (соли/фенол)")),
                ("qc_status", models.CharField(choices=[("pending", "Ожидает оценки QC"), ("passed", "Годна (в работу / хранение)"), ("needs_cleanup", "Требуется очистка"), ("re_extract", "Перевыделить ДНК")], default="pending", max_length=20, verbose_name="Статус качества ДНК (QC)")),
                ("notes", models.TextField(blank=True, verbose_name="Примечания по выделению и качеству")),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="Создано")),
                ("extracted_by", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="natcenter_extractions", to=settings.AUTH_USER_MODEL, verbose_name="Кто выделял")),
                ("gel_lane", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="natcenter_batches", to="lab.electrophoresislane", verbose_name="Дорожка контроля на форезе")),
                ("sample", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="natcenter_records", to="lab.sample", verbose_name="Образец / Проба")),
            ],
            options={
                "verbose_name": "Запись Наццентра (ДНК и QC)",
                "verbose_name_plural": "Наццентр: культуры, выделение и качество ДНК",
                "ordering": ["-extracted_on", "-pk"],
            },
        ),
        migrations.CreateModel(
            name="NatCenterAliquot",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("label", models.CharField(default="Сток", max_length=120, verbose_name="Назначение аликвоты (Сток / Рабочая 20 нг/мкл / Дубль)")),
                ("volume_ul", models.DecimalField(decimal_places=2, max_digits=8, validators=[django.core.validators.MinValueValidator(Decimal("0.10"))], verbose_name="Объём, мкл")),
                ("concentration_ng_ul", models.DecimalField(blank=True, decimal_places=2, max_digits=9, null=True, verbose_name="Концентрация, нг/мкл")),
                ("well_position", models.CharField(blank=True, max_length=20, verbose_name="Позиция в коробке / лунка (например, A1)")),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="Создано")),
                ("batch", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="aliquots", to="lab.natcenterbatch", verbose_name="Запись Наццентра")),
                ("source_block", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="natcenter_aliquots", to="lab.sourceblock", verbose_name="Планшет 96 лунок (если в блоке)")),
                ("storage_place", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="natcenter_aliquots", to="lab.storageplace", verbose_name="Место хранения")),
            ],
            options={
                "verbose_name": "Аликвота Наццентра",
                "verbose_name_plural": "Аликвоты и хранение (Наццентр)",
                "ordering": ["pk"],
            },
        ),
        migrations.CreateModel(
            name="KnowledgeArticle",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("title", models.CharField(max_length=200, verbose_name="Заголовок совета / метода")),
                ("category", models.CharField(choices=[("pcr", "ПЦР и праймеры"), ("restriction", "Рестрикция и ферменты"), ("electrophoresis", "Форез и детекция"), ("dna_extraction", "Выделение и очистка ДНК"), ("equipment", "Работа с приборами"), ("general", "Общие советы и ТБ")], default="pcr", max_length=30, verbose_name="Категория")),
                ("context_module", models.CharField(choices=[("all", "Показывать везде"), ("assays", "Постановки ПЦР / рестрикции"), ("electrophoresis", "Форезы (Электрофорез)"), ("dna_extraction", "Выделение ДНК"), ("natcenter", "Наццентр"), ("solutions", "Приготовление растворов"), ("equipment", "Приборы")], default="all", max_length=30, verbose_name="Где показывать подсказку")),
                ("kind", models.CharField(choices=[("lifehack", "Лайфхак"), ("method", "Методика / Гайд"), ("infographic", "Инфографика / Памятка")], default="lifehack", max_length=20, verbose_name="Формат")),
                ("summary", models.CharField(max_length=300, verbose_name="Краткая суть (1–2 предложения)")),
                ("content", models.TextField(verbose_name="Подробное описание / шаги / почему это работает")),
                ("infographic_url", models.CharField(blank=True, max_length=400, verbose_name="Ссылка на картинку / инфографику (необязательно)")),
                ("is_verified", models.BooleanField(default=False, verbose_name="Проверено руководителем")),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="Создано")),
                ("author", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="knowledge_articles", to=settings.AUTH_USER_MODEL, verbose_name="Автор")),
            ],
            options={
                "verbose_name": "Заметка / Лайфхак",
                "verbose_name_plural": "База знаний, методы и лайфхаки",
                "ordering": ["-is_verified", "category", "title"],
            },
        ),
    ]
