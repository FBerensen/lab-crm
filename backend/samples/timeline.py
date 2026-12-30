"""Хронология одного образца. В память попадают только события открытой страницы."""
import json

from django.core.paginator import Paginator
from django.db.models import F, Q, Value
from django.http import JsonResponse
from django.utils import timezone

from .access import sample_api
from lab.models import (
    Audit, NatCenterBatch, NatCenterStageEvent, Sample, SampleCustody, WorkLog, lead,
)
from .records import _visible


def _index(qs, label, field="created_at"):
    return qs.order_by().values(event_id=F("pk"), stamp=F(field), source=Value(label))


def _event(event):
    people = [event.actor.username] if event.actor_participated else []
    people.extend(sorted(person.username for person in event.teammates.all()))
    state = "Отметка снята" if event.status == "pending" else event.get_status_display()
    return {
        "title": f"{event.get_stage_display()} · {state}",
        "actor": event.actor.username, "people": people, "day": event.worked_on,
        "message": event.comment, "past": not event.current,
    }


def _move(item):
    holder = item.recipient.username if item.recipient_id else ""
    return {
        "title": item.get_action_display(), "actor": item.actor.username, "day": item.day,
        "message": " → ".join(filter(None, [item.source_name, holder, item.target_name])),
    }


def _work(item):
    return {
        "title": item.operation, "actor": item.actor.username, "day": item.actual_day,
        "message": item.detail, "correction": item.correction_of_id,
    }


def _changes(sample_id):
    # В аудите есть и закрытые служебные записи. Здесь нужны только
    # известных вида изменений, сохранённых worklog.modules.expenses.record.
    actions = Q()
    for action in ("Регистрация паспорта", "Привязка Наццентра", "Изменение проектов образца", "Данные пробы"):
        prefix = json.dumps({"действие": action}, ensure_ascii=False)[:-1]
        actions |= Q(detail__startswith=prefix)
    return Audit.objects.filter(actions, entity=Sample._meta.label, object_id=str(sample_id)).select_related("actor")


def _change(item):
    try:
        detail = json.loads(item.detail)
    except ValueError:
        detail = {}
    return {"title": detail.get("действие", "Изменение паспорта"),
            "actor": item.actor.username, "message": detail.get("код", "")}


@sample_api("GET")
def history(request, sample_id):
    if not Sample.objects.filter(pk=sample_id).exists():
        return JsonResponse({"error": "Паспорт не найден."}, status=404)
    # Выборки для получения подробностей сохраняют те же ограничения доступа,
    # в том числе если руководитель заменил заключение между двумя запросами.
    records = _visible(sample_id, request.user, lead(request.user))
    batches = NatCenterBatch.objects.filter(sample_id=sample_id)
    sources = {
        "passport": (_changes(sample_id), "created_at", _change),
        "batch": (batches.select_related("registered_by", "sample"), "created_at", lambda b: {
            "title": "Регистрация в Наццентре", "message": b.display_code,
            "actor": b.registered_by.username if b.registered_by_id else "",
        }),
        "center": (NatCenterStageEvent.objects.filter(batch__sample_id=sample_id)
                   .select_related("actor").prefetch_related("teammates"), "recorded_at", _event),
        "log": (WorkLog.objects.filter(samples=sample_id).select_related("actor"), "created_at", _work),
        "storage": (SampleCustody.objects.filter(sample_id=sample_id).select_related("recipient", "actor"),
                    "created_at", _move),
        "record": (records.select_related("author"), "created_at", lambda r: {
            "title": "Заключение передано на рассмотрение", "actor": r.author.username, "message": r.original_name,
        }),
        "decision": (records.filter(reviewed_at__isnull=False).select_related("reviewer"), "reviewed_at", lambda r: {
            "title": "Заключение возвращено" if r.state == "returned" else "Заключение утверждено",
            "actor": r.reviewer.username, "message": r.comment,
        }),
    }
    indexes = [_index(qs, key, field) for key, (qs, field, _) in sources.items()]
    feed = indexes[0].union(*indexes[1:], all=True).order_by("-stamp", "source", "-event_id")
    page = Paginator(feed, 20).get_page(request.GET.get("page"))
    items = list(page)
    details = {}
    for key, (qs, _, render) in sources.items():
        ids = [row["event_id"] for row in items if row["source"] == key]
        if ids:
            for obj in qs.filter(pk__in=ids):
                details[key, obj.pk] = render(obj)
    rows = []
    for item in items:
        data = details.get((item["source"], item["event_id"]))
        if data:
            rows.append({**data, "source": item["source"], "at": timezone.localtime(item["stamp"]),
                         "id": item["event_id"]})
    return JsonResponse({"rows": rows, "page": page.number, "pages": page.paginator.num_pages,
                         "total": page.paginator.count})
