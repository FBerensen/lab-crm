"""Текущее состояние карточек и завершение работ за период."""
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db.models import Case, CharField, Count, FilteredRelation, Prefetch, Q, Value, When
from django.db.models.functions import Coalesce, Greatest
from django.http import JsonResponse
from django.utils import timezone

from api.access import staff_api
from lab.models import lead
from . import statistics, tracking
from .models import NatCenterBatch as Batch, NatCenterStageEvent as Event

Stage = Event.Stage
Status = Event.Status
PAGE_SIZE = 12


def _batches():
    # Уникальность действующей отметки на этап сохраняет одну строку на карточку.
    # Соединяем каждый этап один раз для всех счётчиков и даты завершения.
    joins = {}
    statuses = {}
    legacy = {Stage.EXTRACTION: "extracted_on", Stage.MEASUREMENT: "concentration_ng_ul"}
    for stage in Stage.values:
        alias = "mark_" + stage
        joins[alias] = FilteredRelation("events", condition=Q(events__current=True, events__stage=stage))
        fallback = Value(Status.PENDING.value)
        if stage in legacy:
            fallback = Case(
                When(**{legacy[stage] + "__isnull": False}, then=Value(Status.DONE.value)),
                default=fallback, output_field=CharField(),
            )
        statuses[stage] = Coalesce(alias + "__status", fallback)
    # У старого измерения нет даты. Повтор уже учтённой даты не меняет
    # максимум и предотвращает NULL в скалярной функции MAX на SQLite.
    return Batch.objects.alias(**joins).alias(**statuses).alias(finished_on=Greatest(
        "mark_germination__worked_on", "mark_fixation__worked_on",
        Coalesce("mark_extraction__worked_on", "extracted_on"),
        Coalesce("mark_measurement__worked_on", "mark_germination__worked_on"),
    ))


def _filters(start, end):
    complete = Q(**{stage: Status.DONE for stage in Stage.values})
    untouched = Q(**{stage: Status.PENDING for stage in Stage.values})
    failed = Q()
    for stage in Stage.values:
        failed |= Q(**{stage: Status.FAILED})
    finished = complete
    if start:
        finished &= Q(finished_on__gte=timezone.localdate(start))
    if end:
        finished &= Q(finished_on__lte=timezone.localdate(end))
    filters = {
        "all": Q(), "complete": complete, "started": ~(complete | untouched | failed),
        "untouched": untouched, "failed": failed, "finished": finished,
    }
    for stage in Stage.values:
        for status in Status.values:
            filters[f"{stage}:{status}"] = Q(**{stage: status})
    return filters


def _totals(filters):
    return _batches().aggregate(**{
        key: Count("pk", filter=condition) if condition else Count("pk")
        for key, condition in filters.items()
    })


def _summary(totals):
    return {
        "counts": {key: value for key, value in totals.items() if ":" not in key},
        "stages": {
            stage: {status: totals[f"{stage}:{status}"] for status in Status.values}
            for stage in Stage.values
        },
    }


def snapshot(start=None, end=None):
    """Сводка без карточек. Границы периода влияют только на число завершённых за период."""
    return _summary(_totals(_filters(start, end)))


@staff_api("GET")
def samples(request):
    if not lead(request.user):
        return JsonResponse({"error": "Статистика доступна только руководителям."}, status=403)
    try:
        start, end = statistics._bounds(request.GET)
    except ValidationError as exc:
        return JsonResponse({"error": exc.messages[0]}, status=400)

    selected = request.GET.get("filter", "all")
    filters = _filters(start, end)
    if selected != "counts" and selected not in filters:
        return JsonResponse({"error": "Неизвестный фильтр."}, status=400)

    totals = _totals(filters)
    total = totals.get(selected, totals["all"])
    # Число подходящих строк уже есть. Не выполняем ещё один COUNT по журналу.
    page = Paginator(range(total), PAGE_SIZE).get_page(request.GET.get("page"))
    rows = []
    if selected != "counts" and total:
        events = Event.objects.filter(current=True).select_related("actor").prefetch_related("teammates")
        qs = _batches().filter(filters[selected]).order_by("-pk").select_related(
            "sample", "registered_by", "extracted_by", "accession",
        ).prefetch_related(Prefetch("events", queryset=events, to_attr="current_events"))
        rows = [tracking._row(batch, request.user, True) for batch in qs[page.start_index() - 1:page.end_index()]]
    return JsonResponse({
        **_summary(totals), "rows": rows, "total": total,
        "page": page.number, "pages": page.paginator.num_pages,
    })
