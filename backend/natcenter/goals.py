"""Годовой план Наццентра и учёт выполненных работ по отдельным образцам."""
from collections import Counter

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import F, FilteredRelation, Q
from django.db.models.functions import Coalesce
from django.http import JsonResponse
from django.utils import timezone

from api.access import staff_api
from lab.models import lead
from .models import (
    NatCenterAccession, NatCenterAnnualGoal as Plan, NatCenterBatch as Batch,
    NatCenterCropGoal as CropGoal, NatCenterStageEvent as Event,
)
from .registration import _key, _text


def _progress(year):
    # Проверяем наличие действующей отметки за любой год. Дату старой
    # карточки используем только при полном отсутствии такой отметки.
    completed = (
        Batch.objects.annotate(extraction=FilteredRelation(
            "events", condition=Q(events__current=True, events__stage=Event.Stage.EXTRACTION),
        ))
        .filter(
            Q(extraction__status=Event.Status.DONE, extraction__worked_on__year=year)
            | Q(extraction__isnull=True, extracted_on__year=year)
        )
        .annotate(day=Coalesce("extraction__worked_on", "extracted_on"))
        .order_by("day", "pk")
        .values_list("sample_id", "crop", "day")
    )
    monthly = [0] * 12
    crops = Counter()
    seen = set()
    for sample_id, crop, day in completed.iterator():
        # Несколько старых карточек одной пробы относятся к первой дате за год.
        # У новых карточек без ссылки на Sample единицей учёта служит сама карточка.
        if sample_id is not None:
            if sample_id in seen:
                continue
            seen.add(sample_id)
        monthly[day.month - 1] += 1
        crops[_key(crop)] += 1
    return monthly, crops


def _choices():
    names = Batch.objects.order_by().values_list("crop", flat=True).union(
        NatCenterAccession.objects.order_by().values_list("crop", flat=True),
        CropGoal.objects.values_list("crop", flat=True),
    )
    choices = {}
    for name in names.order_by("crop"):
        if name.strip():
            choices.setdefault(_key(name), name.strip())
    return choices


def plan_for_year(year, *, include_choices=True):
    """План и фактические показатели для API и отчётов руководителей."""
    # Версия и подцели читаются в одном запросе, даже если план редактируют одновременно.
    rows = list(Plan.objects.filter(year=year).order_by("crops__pk").values(
        "target", "revision", "updated_by__username", "updated_at",
        "crops__crop", "crops__crop_key", "crops__target",
    ))
    plan = rows[0] if rows else {}
    monthly, completed = _progress(year)
    choices = _choices() if include_choices else {}
    goals = []
    for row in rows:
        key = row["crops__crop_key"]
        if key is not None:
            choices[key] = row["crops__crop"]
            goals.append({"crop": row["crops__crop"], "target": row["crops__target"], "done": completed[key]})
    return {
        "year": year, "target": plan.get("target", 0), "revision": plan.get("revision", 0),
        "monthly": monthly, "done": sum(monthly), "crops": goals,
        "choices": [choices[key] for key in sorted(choices)],
        "updated_by": plan.get("updated_by__username") or "", "updated_at": plan.get("updated_at"),
    }


def _target(value):
    if type(value) is not int or not 1 <= value < 2**31:
        raise ValidationError("План должен быть положительным целым числом до 2 147 483 647.")
    return value


def _crop_goals(year, rows, target):
    if not isinstance(rows, list):
        raise ValidationError("Передайте список культур.")
    goals = {}
    for row in rows:
        if not isinstance(row, dict):
            raise ValidationError("Проверьте строки плана по культурам.")
        crop = _text(row.get("crop"), "Культура", 120)
        key = _key(crop)
        if key in goals:
            raise ValidationError(f"Культура «{crop}» указана несколько раз.")
        goals[key] = CropGoal(plan_id=year, crop=crop, crop_key=key, target=_target(row.get("target")))
    if sum(goal.target for goal in goals.values()) > target:
        raise ValidationError("Сумма по культурам не может превышать общий план.")
    return list(goals.values())


@transaction.atomic
def _replace(year, revision, target, goals, user):
    fields = {"updated_by": user, "updated_at": timezone.now(), "target": target}
    updated = Plan.objects.filter(year=year, revision=revision).update(
        revision=F("revision") + 1, **fields,
    )
    if not updated and revision == 0:
        # При одновременном создании только один запрос запишет уникальный год.
        try:
            with transaction.atomic():
                Plan.objects.create(year=year, revision=1, **fields)
            updated = True
        except IntegrityError:
            if not Plan.objects.filter(year=year).exists():
                raise
    if not updated:
        return JsonResponse({"error": "План уже изменён. Обновите данные и повторите правку."}, status=409)
    CropGoal.objects.filter(plan_id=year).delete()
    CropGoal.objects.bulk_create(goals)
    return JsonResponse(plan_for_year(year))


@staff_api("GET", "POST")
def annual(request, body=None):
    if not lead(request.user):
        return JsonResponse({"error": "План доступен только руководителям и администраторам."}, status=403)
    if request.method == "GET":
        raw = request.GET.get("year", str(timezone.localdate().year))
        year = int(raw) if len(raw) == 4 and raw.isascii() and raw.isdigit() else None
    else:
        year = body.get("year")
    if type(year) is not int or not 2000 <= year <= 2100:
        return JsonResponse({"error": "Укажите год от 2000 до 2100."}, status=400)
    if request.method == "GET":
        return JsonResponse(plan_for_year(year))

    revision = body.get("revision")
    if type(revision) is not int or not 0 <= revision < 2**31 - 1:
        raise ValidationError("Проверьте версию годового плана.")
    target = _target(body.get("target"))
    goals = _crop_goals(year, body.get("crops", []), target)
    return _replace(year, revision, target, goals, request.user)
