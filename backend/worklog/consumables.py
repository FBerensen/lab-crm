"""Предварительный расчёт по плану задачи. Склад меняет только post_expense."""
import json
import re
from collections import defaultdict
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP

from django.core.exceptions import PermissionDenied, ValidationError
from django.core.signing import Signer
from django.db import IntegrityError, transaction
from django.db.models import Exists, OuterRef, Q, Sum
from django.http import JsonResponse
from django.utils import timezone
from django.utils.crypto import constant_time_compare

from api.access import staff_api
from lab.lab6b2_services import ensure_journal_open, lock_journal
from lab.models import Lot, Movement, TaskMaterialPlan, WorkExpenseLine, WorkExpenseRequest, WorkLog
from lab.sample_projects8a import graph_lock
from lab.worklog6 import lock_pending, post_expense, record
from lab.worklog6_permissions import can_edit_pending, can_post

COUNT_UNITS = ("шт", "упак")
ZERO = Decimal("0")
STEP = Decimal("0.0001")
MAX_AMOUNT = Decimal("999999999999.9999")


def with_expenses(journals):
    """Включаем работы с планом ещё до появления первой заявки."""
    plans = TaskMaterialPlan.objects.filter(task_id=OuterRef("task_id"), active=True)
    lines = WorkExpenseLine.objects.filter(worklog_id=OuterRef("pk"))
    return journals.filter(
        Exists(lines) | Q(expense_request__estimate__isnull=False) |
        (Exists(plans) & Q(correction_of__isnull=True) & ~Q(task__status="Завершено")
         & ~Q(laboratory_run__status="closed"))
    )


def _totals(work, lot_ids):
    totals = defaultdict(lambda: defaultdict(lambda: ZERO))
    moves = Movement.objects.filter(
        task_id=work.task_id, lot_id__in=lot_ids, kind__in=("reserve", "release", "use_free", "use_reserved"),
    ).values("lot_id", "kind").annotate(amount=Sum("qty"))
    for m in moves:
        totals[m["lot_id"]][m["kind"]] = m["amount"].quantize(STEP)
    other = WorkExpenseLine.objects.filter(
        worklog__task_id=work.task_id, worklog__expense_request__status="pending", lot_id__in=lot_ids,
    ).exclude(worklog=work).values("lot_id", "mode").annotate(amount=Sum("qty"))
    for line in other:
        totals[line["lot_id"]]["pending_" + line["mode"]] = line["amount"].quantize(STEP)
    return totals


def _suggest(plan, processed, size, remaining):
    if plan.distribution == "once" or not size:
        share = plan.planned_qty
    elif processed:
        share = plan.planned_qty * processed / size
    else:
        return None
    if plan.unit_snapshot in COUNT_UNITS:
        return min(share.to_integral_value(rounding=ROUND_CEILING), remaining.to_integral_value(rounding=ROUND_FLOOR))
    # Округляем только предложение. Фактический расход не округляется.
    return min(share.quantize(STEP, rounding=ROUND_HALF_UP), remaining)


def _sheet(work, user, approver, *, lock=False):
    request = getattr(work, "expense_request", None)
    saved = request.estimate if request else None
    posted = bool(request and request.status == "posted")
    members = sorted(work.samples.values_list("pk", flat=True))
    scope = set(work.task.samples.values_list("pk", flat=True)) if work.task_id else set()
    if work.task_id and work.task.sample_id:
        scope.add(work.task.sample_id)
    changed = bool(saved and (saved["members"] != members or saved["task"] != work.task_id))
    closed = bool((work.task_id and work.task.status == "Завершено") or
                  (work.laboratory_run_id and work.laboratory_run.status != "running"))
    plans = {}
    if work.task_id and not posted and not work.correction_of_id:
        plans = {p.lot_id: p for p in work.task.material_plans.filter(active=True)}
    lines = list(work.expense_lines.order_by("pk").values("pk", "lot_id", "mode", "qty"))
    actual = {(line["lot_id"], line["mode"]): line["qty"] for line in lines}
    previous = {r["id"]: r for r in saved["rows"]} if saved else {}
    ids = set(plans) | {line["lot_id"] for line in lines} | set(previous)
    lots = Lot.objects.filter(pk__in=ids).order_by("pk")
    if lock:
        lots = lots.select_for_update()
    lots = list(lots)
    totals = _totals(work, ids) if work.task_id and not posted else defaultdict(lambda: defaultdict(lambda: ZERO))
    rows = []
    for lot in lots:
        key = lot.pk
        plan = plans.get(key)
        facts = totals[key]
        spent = facts["use_free"] + facts["use_reserved"]
        pending = facts["pending_use_free"] + facts["pending_use_reserved"]
        reserve = max(ZERO, facts["reserve"] - facts["release"] - facts["use_reserved"])
        remaining = max(ZERO, plan.planned_qty - spent - pending) if plan else None
        suggested = _suggest(plan, len(members), len(scope), remaining) if plan else None
        old = previous.get(key)
        row = {
            "id": key, "name": lot.name, "code": lot.code, "unit": lot.unit,
            "counted": lot.unit in COUNT_UNITS,
            "plan": plan.planned_qty if plan else None, "distribution": plan.distribution if plan else "",
            "spent": spent, "pending": pending, "remaining": remaining, "suggested": suggested,
            "available": lot.free, "reserve": reserve, "usable": lot.released and not lot.expired,
            "reserved_first": max(ZERO, reserve - facts["pending_use_reserved"]),
            "free": actual.get((key, "use_free"), ZERO), "reserved": actual.get((key, "use_reserved"), ZERO),
            "baseline": old["suggested"] if old else None,
        }
        rows.append(row)
    result = {
        "id": work.pk, "task": work.task.title if work.task_id else "", "operation": work.operation,
        "actor": work.actor.username, "day": work.actual_day, "samples": len(members), "size": len(scope),
        "rows": rows, "posted": posted, "has_lines": bool(lines), "changed": changed, "closed": closed,
        "can_post": approver, "assay_id": request.assay_id if request else None,
        "from_form": bool(saved and saved.get("source") == "form"),
        "saved_by": saved["author"] if saved else "", "saved_at": saved["at"] if saved else None,
        "posted_by": request.posted_by.username if posted else "",
        "posted_at": timezone.localtime(request.posted_at) if posted else None,
        "editable": not posted and not closed and bool(rows) and can_edit_pending(user, work),
        "approvable": approver and bool(lines) and not (changed or posted or closed),
    }
    if not posted:
        payload = [user.pk, work.task_id, work.laboratory_run_id, members, sorted(scope), lines, result]
        result["revision"] = Signer(salt="worklog.consumables").signature(json.dumps(payload, default=str))
    return result, members, lines


def _amount(value, row):
    pattern = r"[0-9]{1,12}" if row["counted"] else r"[0-9]{1,12}(?:[.,][0-9]{1,4})?"
    if not isinstance(value, str) or not re.fullmatch(pattern, value):
        requirement = "целое число" if row["counted"] else "число с точностью до 4 знаков после запятой"
        raise ValidationError(f'{row["name"]} ({row["unit"]}) — укажите неотрицательное {requirement}.')
    return Decimal(value.replace(",", "."))


def _save(work, user, data, members, before, items):
    rows = {r["id"]: r for r in data["rows"]}
    if not isinstance(items, list) or len(items) != len(rows):
        raise ValidationError("Проверьте состав расходников.")
    quantities = {}
    snapshot = []
    for item in items:
        if not isinstance(item, dict) or set(item) != {"id", "free", "reserved"} or type(item["id"]) is not int:
            raise ValidationError("Проверьте строки фактического расхода.")
        row = rows.pop(item["id"], None)
        if not row:
            raise ValidationError("Позиция не входит в расчёт или указана дважды.")
        free, reserved = _amount(item["free"], row), _amount(item["reserved"], row)
        if free + reserved > MAX_AMOUNT:
            raise ValidationError("Слишком большое количество.")
        if reserved > row["reserve"]:
            raise ValidationError(f'{row["name"]} — превышен резерв этой задачи.')
        if free:
            quantities[(row["id"], "use_free")] = free
        if reserved:
            quantities[(row["id"], "use_reserved")] = reserved
        snapshot.append({
            "id": row["id"], "unit": row["unit"], "distribution": row["distribution"],
            "actual": str(free + reserved),
            **{k: str(row[k]) if row[k] is not None else None for k in ("plan", "remaining", "suggested")},
        })
        if data["from_form"]:
            snapshot[-1]["suggested"] = row["baseline"]

    # Состав и единицы сверены под блокировками. Все значения в единицах склада.
    _, request = lock_pending(work.pk)
    touched = {r["id"] for r in snapshot}
    remove, update = [], []
    for line in work.expense_lines.filter(lot_id__in=touched):
        value = quantities.pop((line.lot_id, line.mode), ZERO)
        if not value:
            remove.append(line.pk)
        elif line.qty != value:
            line.qty = value
            update.append(line)
    if remove:
        work.expense_lines.filter(pk__in=remove).delete()
    WorkExpenseLine.objects.bulk_update(update, ["qty"])
    WorkExpenseLine.objects.bulk_create([
        WorkExpenseLine(worklog=work, lot_id=lot_id, mode=mode, qty=qty)
        for (lot_id, mode), qty in quantities.items()
    ])
    request.estimate = {
        "task": work.task_id, "members": members, "size": data["size"], "author": user.username,
        "at": timezone.localtime().isoformat(), "rows": snapshot, "has_lines": work.expense_lines.exists(),
    }
    if data["from_form"]:
        request.estimate["source"] = "form"
    request.save(update_fields=["estimate"])
    record(user, request, {
        "действие": "Сохранение факта без списания", "журнал": work.pk, "расчёт": request.estimate,
        "было": before, "стало": list(work.expense_lines.order_by("pk").values("pk", "lot_id", "mode", "qty")),
    })


def _read_work(work_id, user, *, lock):
    if not 0 < work_id < 2**63:
        raise WorkLog.DoesNotExist
    approver = can_post(user)
    if lock:
        graph_lock()
        lock_journal(work_id, for_expense=False)
    work = WorkLog.objects.select_related("actor", "task", "laboratory_run", "expense_request__posted_by").get(pk=work_id)
    if not approver and work.actor_id != user.pk:
        raise PermissionDenied
    return work, _sheet(work, user, approver, lock=lock)


def _detail(work_id, user, body):
    work, (data, members, before) = _read_work(work_id, user, lock=body is not None)
    if body is None:
        return JsonResponse(data)
    action = body.get("action")
    if action not in ("save", "post") or set(body) != ({"action", "revision", "items"} if action == "save"
                                                       else {"action", "revision"}):
        raise ValidationError("Укажите действие и проверьте состав заявки.")
    if action == "post" and not data["can_post"]:
        raise PermissionDenied
    if data["posted"]:
        if action == "post":
            return JsonResponse({"created": False})
        return JsonResponse({"error": "Расход уже проведён. Исправление недоступно."}, status=409)
    if not isinstance(body["revision"], str) or not constant_time_compare(data["revision"], body["revision"]):
        return JsonResponse({"error": "Данные изменились. Обновите расчёт и сверьте факт ещё раз."}, status=409)
    if action == "post":
        if not data["approvable"]:
            raise ValidationError("Нет готовой к проведению заявки. Проверьте состав и сохраните факт.")
        return JsonResponse({"created": post_expense(work_id, user)})
    if not data["editable"]:
        raise PermissionDenied
    _save(work, user, data, members, before, body["items"])
    return JsonResponse({"saved": True})


class ExpenseConflict(Exception):
    """Запись уже занята или её условия изменились с момента просмотра."""


def available_expenses(user):
    jobs = with_expenses(WorkLog.objects.filter(actor=user, expense_request__assay__isnull=True))
    jobs = jobs.exclude(expense_request__status="posted").exclude(task__status="Завершено").exclude(
        laboratory_run__status__in=("closed", "draft"),
    )
    return list(jobs.order_by("-actual_day", "-pk").values("id", "actual_day", "operation", "task__title")[:100])


def _proposed_items(rows):
    items = []
    for row in rows:
        qty = row["suggested"]
        if qty is None:
            raise ValidationError("Сначала укажите фактический расход в журнале работ.")
        reserve = row["reserved_first"]
        if row["counted"]:
            reserve = reserve.to_integral_value(rounding=ROUND_FLOOR)
        used = min(qty, reserve)
        items.append({"id": row["id"], "free": str(qty - used), "reserved": str(used)})
    return items


def attach_expense(assay, user, selection):
    """В транзакции бланка проводим только выбранную складскую заявку из журнала."""
    if (not isinstance(selection, dict) or set(selection) != {"worklog", "revision"}
            or type(selection["worklog"]) is not int or not isinstance(selection["revision"], str)):
        raise ValidationError("Выберите запись журнала и проверьте расход.")
    try:
        work, (data, members, before) = _read_work(selection["worklog"], user, lock=True)
    except WorkLog.DoesNotExist as exc:
        raise ExpenseConflict("Запись журнала не найдена. Обновите список.") from exc
    if work.actor_id != user.pk or assay.actor_id != user.pk:
        raise PermissionDenied
    if data["assay_id"] or data["posted"]:
        raise ExpenseConflict("Эта запись уже привязана к бланку или проведена. Повторного списания нет.")
    if not constant_time_compare(data["revision"], selection["revision"]):
        raise ExpenseConflict("Заявка или остатки изменились. Обновите расход и проверьте его ещё раз.")
    if data["changed"] or not data["editable"]:
        raise ValidationError("Сверьте состав работы и сохраните факт в журнале.")
    ensure_journal_open(work)
    if not before and not data["saved_by"]:
        _save(work, user, data, members, before, _proposed_items(data["rows"]))
    if not work.expense_lines.exists():
        raise ValidationError("Все количества нулевые. Сохраните бланк без списания или измените факт.")
    request = WorkExpenseRequest.objects.select_for_update().get(worklog=work)
    request.assay = assay
    request.save(update_fields=["assay"])
    if data["can_post"]:
        post_expense(work.pk, user)
    record(user, request, {"действие": "Привязка расхода к бланку", "бланк": assay.pk,
                           "журнал": work.pk, "проведено": data["can_post"]})
    return {"worklog": work.pk, "posted": data["can_post"]}


@staff_api("GET", "POST")
def consumables(request, body=None, *, work_id):
    try:
        if body is None:
            return _detail(work_id, request.user, None)
        with transaction.atomic():
            return _detail(work_id, request.user, body)
    except WorkLog.DoesNotExist:
        return JsonResponse({"error": "Запись журнала не найдена."}, status=404)
    except PermissionDenied:
        return JsonResponse({"error": "Нет права на это действие с расходом."}, status=403)
    except IntegrityError:
        return JsonResponse({"error": "Заявка изменилась. Обновите расчёт."}, status=409)
