from django.db import migrations


def seed_defaults(apps, schema_editor):
    db = schema_editor.connection.alias
    Instrument = apps.get_model("lab", "Instrument")
    KnowledgeArticle = apps.get_model("lab", "KnowledgeArticle")

    instruments = [
        ("Bio-Rad C1000 Touch", "C1000-1", "ПЦР-комната", "thermocycler", "rows_a_h", "Градиент по рядам A (макс) → H (мин), 96 лунок."),
        ("Eppendorf Mastercycler", "EPP-1", "ПЦР-комната", "thermocycler", "cols_1_12", "Градиент по колонкам 1 (мин) → 12 (макс), 96 лунок."),
        ("Нанофор 05 (генетический анализатор)", "NANOFOR-05", "Секвенирование", "sequencer", "none", "Фрагментный анализ и секвенирование по Сэнгеру."),
        ("Камера горизонтального фореза №1", "GEL-1", "Форезная", "electrophoresis", "none", "Стандартный агарозный гель-электрофорез."),
    ]
    for name, code, room, kind, grad, notes in instruments:
        Instrument.objects.using(db).get_or_create(
            code=code,
            defaults={"name": name, "room": room, "kind": kind, "gradient_axis": grad, "notes": notes},
        )

    articles = [
        (
            "Прогрев старых праймеров на 95 °C перед ПЦР",
            "pcr", "assays", "lifehack",
            "Если старые праймеры начали плохо работать — прогрей их 2–3 минуты на 95 °C и быстро охлади на льду.",
            "Со временем в разведённых праймерах образуются вторичные структуры, шпильки и димеры. Короткий прогрев при 95 °C разрушает межмолекулярные связи, а быстрое охлаждение на льду не даёт им собраться обратно перед добавлением в мастер-микс.",
            True,
        ),
        (
            "Разведение ампликонов водой при перегрузе на форезе",
            "electrophoresis", "electrophoresis", "lifehack",
            "При перегрузе (размытых «толстых» бендах) разведи ампликон водой 1:3 – 1:5 перед нанесением в гель.",
            "Избыток ПЦР-продукта и солей из буфера перегружает лунку и даёт смазанные «улыбки» или жирные нечёткие полосы. Разведение водой снижает ионную силу и концентрацию ДНК, делая бенды тонкими и резкими — особенно важно для близких по размеру аллелей и CAPS-рестрикции.",
            True,
        ),
        (
            "Старт фореза на малом токе, затем увеличение напряжения",
            "electrophoresis", "electrophoresis", "lifehack",
            "Первые 5–7 минут загоняй фрагменты из лунок в гель на низком напряжении (50–60 В), затем поднимай до рабочего (110–130 В).",
            "Плавный вход ДНК в агарозный матрикс на малом токе формирует ровный узкий фронт старта без перегрева лунки и искажения краёв дорожек. После того как краситель полностью вошёл в гель, можно безопасно увеличивать напряжение.",
            True,
        ),
        (
            "Оценка чистоты ДНК Наццентра по NanoDrop (260/280 и 260/230)",
            "dna_extraction", "natcenter", "infographic",
            "Ориентиры чистоты ДНК: A260/280 ≈ 1.8–2.0 (белки), A260/230 ≈ 2.0–2.2 (соли/фенол/гуанидин).",
            "• A260/280 < 1.7 — примесь белков или фенола (возможна ингибиция ПЦР).\n""• A260/230 < 1.8 — остатки солей, полисахаридов (частая проблема при CTAB-выделении из растений) или этанола.\n""• Всегда дублируй оценку спектрофотометра коротким проверочным форезом, чтобы отличить целую геномную ДНК от деградированного шмера.",
            True,
        ),
    ]
    for title, cat, ctx, kind, summary, content, verified in articles:
        KnowledgeArticle.objects.using(db).get_or_create(
            title=title,
            defaults={
                "category": cat, "context_module": ctx, "kind": kind,
                "summary": summary, "content": content, "is_verified": verified,
            },
        )


class Migration(migrations.Migration):
    dependencies = [("lab", "0025_lims_modules")]
    operations = [migrations.RunPython(seed_defaults, migrations.RunPython.noop)]
