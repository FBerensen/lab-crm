"""Складской документ по готовым итогам бланка. Все исходные суммы поступают с сервера."""
import json
from collections import defaultdict
from decimal import Decimal
from uuid import UUID

from django.core.exceptions import ValidationError
from django.core.signing import Signer
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone
from django.utils.crypto import constant_time_compare

from lab.models import FormStockLink, Lot, WorkExpenseLine, WorkExpenseRequest, WorkLog
from lab.worklog6 import post_expense, record
from lab.worklog6_permissions import can_post
from .consumables import ExpenseConflict, MAX_AMOUNT, STEP, ZERO, _amount
from .lot_search import lot_match

# Сколько мкл приходится на единицу учёта. Массу и штуки по объёму не списываем.
VOLUME = {"мкл": 1, "мл": 1000, "л": 1000000}


def _lot(lot):
    return {"id": lot.pk, "code": lot.code, "name": lot.name, "unit": lot.unit,
            "free": lot.free, "usable": lot.released and not lot.expired}


def search_lots(query):
    lots = Lot.objects.filter(unit__in=VOLUME)
    if query:
        lots = lots.filter(lot_match(query.replace("\x00", "")))
    return [_lot(lot) for lot in lots.order_by("name", "code")[:30]]


def _totals(rows):
    totals = defaultdict(Decimal)
    for row in rows:
        label = row["name"].strip()
        amount = Decimal(str(row["total_volume_ul"]))
        if not amount.is_finite() or amount < 0:
            raise ValidationError("Невозможно учесть отрицательный или неопределённый итог.")
        if amount:
            if not label or len(label) > 160:
                raise ValidationError("Проверьте название строки бланка.")
            totals[label] += amount
    return totals


def review(user, rows, links, *, lock=False):
    totals = _totals(rows)
    if not isinstance(links, dict) or any(
        name not in totals or type(pk) is not int or not 0 < pk < 2**63 for name, pk in links.items()
    ):
        raise ValidationError("Проверьте выбранные складские позиции.")
    chosen = dict(FormStockLink.objects.filter(actor=user, label__in=totals).values_list("label", "lot_id"))
    chosen.update(links)
    lots = Lot.objects.filter(
        Q(pk__in=chosen.values()) | Q(code__in=totals) | Q(name__in=totals), unit__in=VOLUME,
    ).order_by("pk")
    if lock:
        lots = lots.select_for_update()
    by_id, by_code, by_name = {}, {}, defaultdict(list)
    for lot in lots:
        by_id[lot.pk] = by_code[lot.code] = lot
        by_name[lot.name].append(lot)

    entries = []
    for label, amount in totals.items():
        matches = by_name[label]
        if label in chosen:
            lot = by_id.get(chosen[label])
        else:
            lot = by_code.get(label)
            if not lot and len(matches) == 1:
                lot = matches[0]
        entries.append({
            "label": label, "total": format(amount, "f"), "lot": _lot(lot) if lot else None,
            "ambiguous": not lot and len(matches) > 1,
        })
    result = {"rows": entries, "can_post": can_post(user)}
    payload = json.dumps([user.pk, result], default=str)
    result["revision"] = Signer(salt="worklog.form_stock").signature(payload)
    return result


def _group(entries, changes):
    if not isinstance(changes, dict) or set(changes) - {entry["label"] for entry in entries}:
        raise ValidationError("Проверьте изменённые строки расхода.")
    groups = {}
    for entry in entries:
        label, lot = entry["label"], entry["lot"]
        total = Decimal(entry["total"])
        actual = _amount(changes[label], {"name": label, "unit": "мкл", "counted": False}) if label in changes else total
        entry["actual"] = str(actual)
        if lot is None:
            if actual:
                raise ValidationError(f"Укажите складскую позицию для строки «{label}».")
            continue
        row = groups.setdefault(lot["id"], {"lot": lot, "suggested": ZERO, "actual": ZERO})
        row["suggested"] += total
        row["actual"] += actual

    for row in groups.values():
        lot = row["lot"]
        unit = VOLUME[lot["unit"]]
        row["suggested"] /= unit
        row["actual"] /= unit
        amount = row["actual"]
        if amount > MAX_AMOUNT or amount != amount.quantize(STEP):
            raise ValidationError(f'{lot["code"]} — проверьте факт. Шаг складского учёта {STEP * unit:g} мкл.')
        if amount and (not lot["usable"] or amount > lot["free"]):
            raise ValidationError(f'{lot["code"]} — партия недоступна или не хватает свободного остатка.')
    if not any(row["actual"] for row in groups.values()):
        raise ValidationError("Нет расхода. Выберите сохранение без списания.")
    return groups


def _duplicate():
    return ExpenseConflict("Этот бланк уже учтён. Повторного списания нет. Проверьте историю бланков.")


def attach_form_stock(user, assay, rows, body):
    """Вызывается внутри общей транзакции создания бланка и экспорта файла."""
    if not isinstance(body, dict) or set(body) != {"uid", "links", "changes", "revision"}:
        raise ValidationError("Обновите данные склада перед сохранением.")
    try:
        uid = UUID(str(body["uid"]))
    except ValueError as exc:
        raise ValidationError("Неверный идентификатор списания.") from exc
    if WorkExpenseRequest.objects.filter(receipt_uid=uid).exists():
        raise _duplicate()
    data = review(user, rows, body["links"], lock=True)
    if not isinstance(body["revision"], str) or not constant_time_compare(body["revision"], data["revision"]):
        raise ExpenseConflict("Бланк, партия или остаток изменились. Обновите расход и сверьте итог.")
    groups = _group(data["rows"], body["changes"])
    work = WorkLog.objects.create(
        actor=user, actual_day=assay.actual_day, operation=f"Списание по бланку №{assay.pk}",
        detail=assay.title,
    )
    estimate = {
        "task": None, "members": [], "size": 0, "author": user.username,
        "at": timezone.localtime().isoformat(), "has_lines": True, "source": "form",
        "rows": [{"id": pk, "unit": row["lot"]["unit"], "suggested": format(row["suggested"], "f"),
                  "actual": format(row["actual"], "f")} for pk, row in groups.items()],
    }
    try:
        with transaction.atomic():
            receipt = WorkExpenseRequest.objects.create(
                worklog=work, assay=assay, receipt_uid=uid, estimate=estimate,
            )
    except IntegrityError as exc:
        if WorkExpenseRequest.objects.filter(receipt_uid=uid).exists():
            raise _duplicate() from exc
        raise
    WorkExpenseLine.objects.bulk_create([
        WorkExpenseLine(worklog=work, lot_id=pk, mode="use_free", qty=row["actual"])
        for pk, row in groups.items() if row["actual"]
    ])

    linked = {r["label"]: r["lot"]["id"] for r in data["rows"] if r["lot"] and Decimal(r["actual"])}
    components = list(assay.components.all())
    for item in components:
        item.lot_id = linked.get(item.name.strip())
    assay.components.bulk_update(components, ["lot"])
    for label, pk in sorted(body["links"].items()):
        if linked.get(label) == pk:
            FormStockLink.objects.update_or_create(actor=user, label=label, defaults={"lot_id": pk})
    record(user, receipt, {"действие": "Расход из бланка", "бланк": assay.pk, "журнал": work.pk,
                           "строки_мкл": data["rows"], "расчёт": estimate})
    if data["can_post"]:
        post_expense(work.pk, user)
    return {"worklog": work.pk, "posted": data["can_post"]}
