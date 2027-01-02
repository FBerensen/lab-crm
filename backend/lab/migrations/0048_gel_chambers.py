from django.db import migrations


def add_chambers(apps, schema_editor):
    instruments = apps.get_model("lab", "Instrument").objects.using(schema_editor.connection.alias)
    gels = instruments.filter(kind="electrophoresis", booking_section__in=("", "gels"))
    chambers = [
        ("GEL-1", "Bio-Rad №1", "GEL-BR-1"),
        ("GEL-2", "Bio-Rad №2", "GEL-BR-2"),
        ("GEL-3", "Thermo Fisher №1", "GEL-TF-1"),
        ("GEL-4", "Thermo Fisher №2", "GEL-TF-2"),
    ]
    for code, name, alternate in chambers:
        if gels.filter(name=name).exists():
            continue
        # Сохраняем идентификатор, брони, статус и настройки исходной камеры из 0026.
        if code == "GEL-1" and gels.filter(
            code=code, name="Камера горизонтального фореза №1",
        ).update(name=name):
            continue
        # В действующей лаборатории код мог быть занят другим прибором.
        if instruments.filter(code=code).exists():
            code = alternate
        instruments.get_or_create(
            code=code,
            defaults={"name": name, "kind": "electrophoresis", "room": "Форезная"},
        )


class Migration(migrations.Migration):
    dependencies = [("lab", "0047_gel_labels")]

    # При откате схемы не удаляем приборы, на которые могли уже записаться.
    operations = [migrations.RunPython(add_chambers, migrations.RunPython.noop)]
