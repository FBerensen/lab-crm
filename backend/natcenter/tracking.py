"""Регистрация образцов и отметки сотрудников Наццентра."""
import re
from decimal import Decimal

from django import forms
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Case, CharField, Count, F, FilteredRelation, Prefetch, Q, Subquery, Value, When
from django.db.models.functions import Coalesce, Concat
from django.http import HttpResponse, JsonResponse
from django.utils import timezone

from api.access import staff_api
from lab.models import lead
from users.models import LaboratoryMembership
from .registration import _text, register
from .models import NatCenterAccession, NatCenterBatch as Batch, NatCenterStageEvent as Event

Stage = Event.Stage
Status = Event.Status


@staff_api("GET", natcenter=True)
def template(request):
    from .imports import template_xlsx

    response = HttpResponse(template_xlsx(), content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    response["Content-Disposition"] = 'attachment; filename="natcenter-samples.xlsx"'
    return response


def _with_stages(qs):
    # Уникальность активной отметки на этап позволяет соединить таблицы
    # один раз на этап, не размножая карточки в счётчиках и на страницах.
    joins = {}
    # До введения журнала были известны только дата выделения и числовой результат.
    legacy = {Stage.EXTRACTION: "extracted_on", Stage.MEASUREMENT: "concentration_ng_ul"}
    annotations = {}
    for stage in Stage.values:
        alias = "mark_" + stage
        joins[alias] = FilteredRelation("events", condition=Q(events__current=True, events__stage=stage))
        fallback = Value(Status.PENDING.value)
        if stage in legacy:
            fallback = Case(
                When(**{legacy[stage] + "__isnull": False}, then=Value(Status.DONE.value)),
                default=fallback, output_field=CharField(),
            )
        annotations[stage] = Coalesce(alias + "__status", fallback)
    return qs.alias(**joins).alias(**annotations)


def _events_for(batch):
    return {event.stage: event for event in batch.current_events}


def _eligible(user):
    # Без назначенной лаборатории список пуст. Нельзя выбрать человека из
    # другой лаборатории даже отправив его идентификатор напрямую.
    membership = LaboratoryMembership.objects.filter(user=user, pending=False)
    return get_user_model().objects.filter(
        Q(is_staff=True) | Q(groups__name="Наццентр"), is_active=True,
        lab_membership__laboratory_id=Subquery(membership.values("laboratory_id")[:1]),
        lab_membership__pending=False,
    ).exclude(pk=user.pk).distinct()


@staff_api("GET", natcenter=True)
def team(request):
    colleagues = _eligible(request.user).order_by("username")
    laboratory = LaboratoryMembership.objects.filter(
        user=request.user, pending=False,
    ).values_list("laboratory__name", flat=True).first()
    return JsonResponse({"laboratory": laboratory, "today": timezone.localdate(), "users": [
        {"id": u.pk, "username": u.get_username(), "name": u.get_full_name()} for u in colleagues
    ]})


def _event_data(event):
    return {
        "worked_on": event.worked_on, "actor_participated": event.actor_participated,
        "teammates": sorted(u.get_username() for u in event.teammates.all()),
        "stage": event.stage, "status": event.status,
        "actor": event.actor.get_username(), "at": timezone.localtime(event.recorded_at).isoformat(),
        "comment": event.comment, "concentration": event.concentration, "current": event.current,
    }


def _original(batch, stage):
    if stage == Stage.EXTRACTION and batch.extracted_on:
        return {"stage": stage, "status": Status.DONE, "legacy": True,
                "actor": batch.extracted_by.get_username(), "at": batch.extracted_on.isoformat()}
    if stage == Stage.MEASUREMENT and batch.concentration_ng_ul is not None:
        return {"stage": stage, "status": Status.DONE, "legacy": True,
                "concentration": batch.concentration_ng_ul}
    return None


def _row(batch, user, supervisor):
    by_stage = _events_for(batch)
    marks = {}
    for stage in Stage.values:
        event = by_stage.get(stage)
        if event:
            mark = _event_data(event)
            mark["can_correct"] = supervisor or event.actor_id == user.pk
            mark["remove_only"] = supervisor and event.actor_id != user.pk and event.status == Status.DONE
            if event.actor_id == user.pk:
                mark["team_ids"] = sorted(u.pk for u in event.teammates.all())
        else:
            mark = _original(batch, stage) or {"status": Status.PENDING}
        marks[stage] = mark
    return {
        "id": batch.pk, "code": batch.display_code, "crop": batch.crop,
        "sample_id": batch.sample_id if user.is_staff else None,
        "revision": batch.revision, "marks": marks,
        "catalog_number": batch.accession.catalog_number if batch.accession_id else "",
        "variety": batch.accession.variety if batch.accession_id else "",
        "notes": batch.notes if batch.intake_key or user.is_staff else "",
        "created_at": timezone.localtime(batch.created_at).isoformat(),
        "registered_by": batch.registered_by.get_username() if batch.registered_by_id else None,
    }


def _page_rows(qs, total, page_number, size, user, supervisor):
    # Размер выборки уже известен из сводки. Не повторяем поиск ради COUNT.
    page = Paginator(range(total), size).get_page(page_number)
    rows = []
    if total and qs is not None:
        teammates = get_user_model().objects.only("username")
        events = Event.objects.filter(current=True).select_related("actor").only(
            "batch_id", "stage", "status", "actor__username", "actor_participated",
            "worked_on", "recorded_at", "comment", "concentration", "current",
        ).prefetch_related(Prefetch("teammates", queryset=teammates)).order_by()
        batches = qs.order_by("-pk").select_related(
            "sample", "registered_by", "extracted_by", "accession",
        ).only(
            "intake_code", "intake_key", "crop", "notes", "created_at", "revision",
            "extracted_on", "concentration_ng_ul", "sample__series", "sample__number",
            "registered_by__username", "extracted_by__username", "accession__catalog_number", "accession__variety",
        ).prefetch_related(Prefetch("events", queryset=events, to_attr="current_events"))
        rows = [_row(batch, user, supervisor) for batch in batches[page.start_index() - 1:page.end_index()]]
    return {"rows": rows, "total": total, "page": page.number, "pages": page.paginator.num_pages}


@staff_api("GET", "POST", natcenter=True)
def samples(request, body=None):
    if request.method == "POST":
        return register(request.user, body)

    qs = Batch.objects.all()
    term = request.GET.get("q", "").strip()[:120]
    if term:
        qs = qs.annotate(catalog_code=Concat("sample__series", Value(" №"), "sample__number"))
        # Учитываем кириллицу даже в базах с локалью C. Пользовательский текст
        # экранирован, выражение состоит только из литералов и пар букв.
        pattern = "".join(
            "[" + ch.lower() + ch.upper() + "]" if "а" <= ch.lower() <= "я" or ch.lower() == "ё"
            else re.escape(ch) for ch in term
        )
        qs = qs.filter(Q(intake_code__iregex=pattern) | Q(catalog_code__iregex=pattern)
                       | Q(crop__iregex=pattern) | Q(accession__variety__iregex=pattern)
                       | Q(accession__catalog_number=term))

    complete = Q(**{stage: Status.DONE for stage in Stage.values})
    failed = Q()
    for stage in Stage.values:
        failed |= Q(**{stage: Status.FAILED})
    filters = {"all": Q(), "complete": complete, "unfinished": ~complete, "failed": failed}
    filters.update({stage: ~Q(**{stage: Status.DONE}) for stage in Stage.values})
    filters["unverified"] = Q(accession__isnull=True)
    selected = request.GET.get("filter", "all")
    if selected not in filters:
        return JsonResponse({"error": "Неизвестный фильтр."}, status=400)
    staged = _with_stages(qs)
    counts = staged.aggregate(**{
        key + "_count": Count("pk", filter=condition) if condition else Count("pk")
        for key, condition in filters.items() if key != "unfinished"
    })
    counts["unfinished_count"] = counts["all_count"] - counts["complete_count"]
    # Для этих двух фильтров на самой странице соединения с этапами не нужны.
    if selected not in ("all", "unverified"):
        qs = staged
    supervisor = lead(request.user)
    page = _page_rows(qs.filter(filters[selected]), counts[selected + "_count"], request.GET.get("page"),
                      25, request.user, supervisor)
    return JsonResponse({
        **page,
        "supervisor": supervisor, "catalog_ready": NatCenterAccession.objects.exists(),
        "counts": {key: counts[key + "_count"] for key in filters},
    })


@staff_api("GET", natcenter=True)
def history(request):
    try:
        pk = int(request.GET.get("id", ""))
        if not 0 < pk < 2**63:
            raise ValueError
    except ValueError:
        return JsonResponse({"error": "Выберите образец."}, status=400)
    batch = Batch.objects.select_related("extracted_by").filter(pk=pk).first()
    if not batch:
        return JsonResponse({"error": "Образец не найден."}, status=404)
    entries = [_event_data(e) for e in batch.events.select_related("actor").prefetch_related("teammates")]
    stages = {e["stage"] for e in entries}
    for stage in (Stage.MEASUREMENT, Stage.EXTRACTION):
        if stage not in stages and (entry := _original(batch, stage)):
            entries.append(entry)
    return JsonResponse({"events": entries})


def _measurement(body, stage, status):
    value = body.get("concentration")
    if value is None or value == "":
        return None
    if stage != Stage.MEASUREMENT or status != Status.DONE:
        raise ValidationError("Значение можно указать только для выполненного измерения.")
    if not re.fullmatch(r"[0-9]{1,7}(?:[.,][0-9]{1,2})?", str(value).strip()):
        raise ValidationError("Введите число от 0 до 9 999 999,99 с точностью до сотых.")
    field = forms.DecimalField(min_value=Decimal("0"), max_digits=9, decimal_places=2)
    try:
        return field.clean(str(value).strip().replace(",", "."))
    except ValidationError as exc:
        raise ValidationError("Введите неотрицательное число до 9 999 999,99 с точностью до сотых.") from exc


@staff_api("POST", natcenter=True)
@transaction.atomic
def mark_stage(request, body):
    pk, revision = body.get("id"), body.get("revision")
    stage, status = body.get("stage"), body.get("status")
    if (type(pk) is not int or not 0 < pk < 2**63 or type(revision) is not int
            or not 0 <= revision < 2**31 - 1 or stage not in Stage.values or status not in Status.values):
        raise ValidationError("Проверьте образец, этап и статус.")
    comment = _text(body.get("comment", ""), "Комментарий", 500, required=False)
    concentration = _measurement(body, stage, status)
    members = body.get("team_ids", [])
    participated = body.get("actor_participated", True)
    if type(participated) is not bool or not participated and not members:
        raise ValidationError("Выберите хотя бы одного исполнителя.")
    if (not isinstance(members, list) or len(members) > 100
            or any(type(i) is not int or not 0 < i < 2**63 for i in members)
            or len(members) != len(set(members)) or members and status != Status.DONE):
        raise ValidationError("Проверьте состав команды. Участники указываются для выполненной работы.")
    # Обновление по версии первым берёт блокировку, в том числе при записи в SQLite.
    if not Batch.objects.filter(pk=pk, revision=revision).update(revision=F("revision") + 1):
        return JsonResponse({"error": "Запись уже изменилась. Обновите список и проверьте отметки."}, status=409)
    batch = Batch.objects.select_related("extracted_by", "accession").get(pk=pk)
    if not batch.accession_id or body.get("catalog_number") != batch.accession.catalog_number:
        raise ValidationError("Номер ВИР не сверен или отличается. Проверьте карточку образца.")
    previous = batch.events.filter(current=True, stage=stage).first()
    if previous is None and _original(batch, stage):
        raise ValidationError("Эта отметка перенесена из журнала качества. Исправьте её в исходной карточке.")
    if members and _eligible(request.user).filter(pk__in=members).count() != len(members):
        raise ValidationError("Укажите действующих коллег из своей лаборатории. Проверьте состав команды.")
    if previous and previous.actor_id != request.user.pk:
        if ((previous.status == Status.DONE or status == Status.PENDING)
                and not (status == Status.PENDING and lead(request.user))):
            transaction.set_rollback(True)
            return JsonResponse({"error": "Изменить отметку может её автор. Руководитель может её снять."}, status=403)
    if status == Status.PENDING and (not previous or previous.status == Status.PENDING):
        raise ValidationError("У этого этапа уже нет отметки.")
    if previous:
        if (previous.status == status == Status.DONE and previous.comment == comment
                and previous.concentration == concentration and previous.actor_participated == participated
                and set(members) == set(previous.teammates.values_list("pk", flat=True))):
            raise ValidationError("Такая отметка уже сохранена.")
        previous.current = False
        previous.save(update_fields=["current"])
    # Изменение комментария или состава команды не переносит работу на день правки.
    worked_on = (previous.worked_on if previous and previous.status == status == Status.DONE
                 else timezone.localdate())
    event = Event.objects.create(
        batch=batch, stage=stage, status=status, actor=request.user, worked_on=worked_on,
        comment=comment, concentration=concentration, actor_participated=participated,
    )
    if members:
        event.teammates.add(*members)
    if stage == Stage.EXTRACTION:
        batch.extracted_by = None
        if status == Status.DONE:
            batch.extracted_by = request.user if participated else get_user_model().objects.get(pk=members[0])
        batch.extracted_on = event.worked_on if batch.extracted_by else None
        batch.save(update_fields=["extracted_by", "extracted_on"])
    elif stage == Stage.MEASUREMENT:
        batch.concentration_ng_ul = concentration
        batch.save(update_fields=["concentration_ng_ul"])
    return JsonResponse({"revision": batch.revision, "status": status})
