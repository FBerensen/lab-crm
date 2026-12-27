"""Поиск в списках выбора. Автоматическая привязка требует точного совпадения."""
import re

from django.db import connection
from django.db.models import F, Func, Q, Value
from django.db.models.lookups import IContains


def lot_match(query, prefix=""):
    fields = [prefix + "code", prefix + "name"]
    result = Q()
    for field in fields:
        if not query.isascii() and connection.vendor == "sqlite":
            # В SQLite оператор LIKE не сворачивает регистр кириллицы.
            result |= Q(**{field + "__iregex": re.escape(query)})
        elif not query.isascii() and connection.vendor == "postgresql":
            # В локали C функция upper также ограничена ASCII.
            letters = "абвгдеёжзийклмнопрстуфхцчшщъыьэюя"
            lower = Func(F(field), Value(letters.upper()), Value(letters), function="TRANSLATE")
            result |= Q(IContains(lower, query.lower()))
        else:
            result |= Q(**{field + "__icontains": query})
    return result
