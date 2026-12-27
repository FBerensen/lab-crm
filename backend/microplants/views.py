"""Закрытый интерфейс МКР. UUID в QR определяет карточку, но не даёт прав доступа."""
import re
from datetime import date
from decimal import Decimal
from uuid import UUID

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Count, Q, Sum
from django.http import JsonResponse
from django.utils import timezone

from api.access import staff_api
from lab.models import lead
from worklog.lot_search import lot_match
from .models import PlantBatch, PlantCard, PlantCost, PlantLabel
from .mutations import (
    Conflict, create_batch, create_card, create_cost, display, free_movements, key, perform, update_card,
)


def _person(user):
    return {"id": user.pk, "name": display(user), "username": user.get_username()}


def _money(amount):
    return format(amount or Decimal(0), ".2f")


def _batch(row):
    return {
        "id": row.pk, "code": row.code, "title": row.title, "date": row.date, "note": row.note,
        "prepared_by": _person(row.prepared_by), "created_by": _person(row.created_by),
        "created_at": timezone.localtime(row.created_at),
    }


def _ref(card):
    return {"token": card.token, "code": card.code}


def _card(row, user, supervisor):
    return {
        **_ref(row), "crop": row.crop, "variety": row.variety, "catalogue": row.catalogue, "origin": row.origin,
        "parent": _ref(row.parent) if row.parent_id else None, "date": row.date, "owner": _person(row.owner),
        "location": row.location, "quantity": row.quantity, "batch": _batch(row.batch) if row.batch_id else None,
        "status": row.status, "status_name": row.get_status_display(), "note": row.note, "revision": row.revision,
        "can_edit": supervisor or user.pk in (row.owner_id, row.created_by_id),
        "created_by": _person(row.created_by), "created_at": timezone.localtime(row.created_at),
    }


def _cost(row):
    return {
        "id": row.pk, "date": row.date, "kind": row.kind, "kind_name": row.get_kind_display(), "title": row.title,
        "quantity": format(row.quantity, "f"), "price": _money(row.price), "unit": row.unit, "total": _money(row.total),
        "note": row.note, "actor": _person(row.actor), "created_at": timezone.localtime(row.created_at),
        "movement": row.movement_id,
    }


def _summary():
    # Каждая строка имеет единственного адресата. Стоимость партии не умножаем на число образцов.
    summary = PlantCard.objects.aggregate(cards=Count("pk"), quantity=Sum("quantity"))
    return {
        "cards": summary["cards"], "quantity": summary["quantity"] or 0, "batches": PlantBatch.objects.count(),
        "cost": _money(PlantCost.objects.aggregate(amount=Sum("total"))["amount"]),
    }


def _page(queryset, request):
    return Paginator(queryset.order_by("-pk"), 24).get_page(request.GET.get("page", 1))


def _query(request):
    return request.GET.get("q", "")[:240].replace("\x00", "").strip()


def _results(page, rows):
    return JsonResponse({
        "rows": rows, "total": page.paginator.count, "page": page.number, "pages": page.paginator.num_pages,
        "statuses": [{"id": k, "name": v} for k, v in PlantCard.Status.choices],
        "summary": _summary(),
    })


def _cost_totals(field, objects):
    ids = [row.pk for row in objects]
    totals = PlantCost.objects.filter(**{field + "__in": ids}).values(field).annotate(amount=Sum("total"))
    return {r[field]: r["amount"] for r in totals}


CHUNK = 20


def _event(event):
    return {
        "id": event.pk, "actor": _person(event.actor), "at": timezone.localtime(event.at),
        "title": event.title, "changes": event.changes, "comment": event.comment,
    }


def _related(row):
    return row.children if isinstance(row, PlantCard) else row.cards


def _chunk(row, part, before=None):
    # Опорный ключ позволяет листать историю, пока коллега добавляет новые записи.
    if part == "costs":
        rows = row.costs.select_related("actor").order_by("-date", "-pk")
        if before:
            day = row.costs.filter(pk=before).values_list("date", flat=True).first()
            if not day:
                raise ValueError
            rows = rows.filter(Q(date__lt=day) | Q(date=day, pk__lt=before))
        render = _cost
    else:
        if part == "events":
            rows = row.events.select_related("actor")
            render = _event
        elif part == "related":
            # Не откладываем внешний ключ, нужный Django для связи с родителем.
            rows = _related(row).only("pk", "token", "code", "parent_id", "batch_id")
            render = _ref
        else:
            raise ValueError
        rows = rows.order_by("-pk")
        if before:
            rows = rows.filter(pk__lt=before)
    items = list(rows[:CHUNK + 1])
    return [render(item) for item in items[:CHUNK]], items[CHUNK - 1].pk if len(items) > CHUNK else None


def _next(row, request):
    try:
        before = int(request.GET.get("before", ""))
        if not 0 < before < 2**63:
            raise ValueError
        records, cursor = _chunk(row, request.GET.get("section"), before)
    except ValueError:
        return JsonResponse({"error": "Проверьте параметры страницы."}, status=400)
    return JsonResponse({"rows": records, "next": cursor})


def _more(row):
    costs, cost_next = _chunk(row, "costs")
    events, event_next = _chunk(row, "events")
    related, related_next = _chunk(row, "related")
    amount = (row.costs.aggregate(total=Sum("total"))["total"] if cost_next
              else sum(Decimal(c["total"]) for c in costs))
    return {
        "events": events, "costs": costs, "cost_total": _money(amount),
        "children" if isinstance(row, PlantCard) else "cards": related,
        "card_count": _related(row).count() if related_next else len(related),
        "next": {"events": event_next, "costs": cost_next, "related": related_next},
    }


def _detail(card, user):
    batch_cost = card.batch.costs.aggregate(amount=Sum("total"))["amount"] if card.batch_id else None
    return {
        **_card(card, user, lead(user)), **_more(card),
        "batch_cost_total": _money(batch_cost),
    }


def _batch_detail(batch):
    return {**_batch(batch), **_more(batch)}


def _post(user, data, model, command, token=None):
    try:
        obj, created = perform(user, data, model, command, token=token)
    except Conflict as exc:
        return JsonResponse({"error": str(exc)}, status=409)
    except PermissionDenied:
        return JsonResponse({"error": "Изменять паспорт может автор, ответственный или руководитель."}, status=403)
    except PlantCard.DoesNotExist:
        return _missing()
    if model is PlantCard:
        result = _detail(obj, user)
    elif model is PlantBatch:
        result = _batch_detail(obj)
    else:
        result = _cost(obj)
    return JsonResponse(result, status=201 if created and token is None else 200)


def _missing():
    return JsonResponse({"error": "Запись не найдена в реестре МКР."}, status=404)


def _cards():
    return PlantCard.objects.select_related("owner", "parent", "batch__prepared_by", "batch__created_by", "created_by")


@staff_api("GET", "POST")
def cards(request, body=None):
    if body is not None:
        return _post(request.user, body, PlantCard, create_card)
    rows = PlantCard.objects.all()
    q = key(_query(request))
    if q:
        clause = Q(search_text__contains=q)
        # По напечатанному номеру восстанавливаем паспорт и при повреждённом QR.
        match = re.fullmatch(r"l([0-9]{6,19})-[0-9a-f]{6}", q)
        if match and 0 < int(match[1]) < 2**63:
            label = PlantLabel.objects.select_related("run").filter(pk=int(match[1])).first()
            if label and label.serial.casefold() == q:
                clause |= Q(pk=label.run.card_id)
        try:
            clause |= Q(token=UUID(q))
        except ValueError:
            pass
        rows = rows.filter(clause)
    if status := request.GET.get("status"):
        if status not in PlantCard.Status.values:
            return JsonResponse({"error": "Выберите состояние образца."}, status=400)
        rows = rows.filter(status=status)
    if batch := request.GET.get("batch"):
        if not batch.isascii() or not batch.isdecimal() or len(batch) > 19 or not 0 < int(batch) < 2**63:
            return JsonResponse({"error": "Проверьте номер партии."}, status=400)
        rows = rows.filter(batch_id=int(batch))
    if request.GET.get("lookup") == "1":
        hits = list(rows.order_by("-pk").values("token", "code", "crop", "variety")[:13])
        return JsonResponse({"rows": hits[:12], "more": len(hits) > 12})
    page = _page(rows.select_related("owner", "batch__prepared_by").defer(
        "note", "origin", "search_text", "batch__note", "batch__search_text",
    ), request)
    amounts = _cost_totals("card_id", page)
    return _results(page, [
        {**_ref(c), "revision": c.revision, "catalogue": c.catalogue, "crop": c.crop, "variety": c.variety, "date": c.date,
         "status": c.status, "status_name": c.get_status_display(), "location": c.location,
         "quantity": c.quantity, "owner": {"name": display(c.owner)}, "cost_total": _money(amounts.get(c.pk)),
         "batch": {"id": c.batch_id, "code": c.batch.code, "prepared_by": {"name": display(c.batch.prepared_by)}}
         if c.batch_id else None} for c in page
    ])


@staff_api("GET", "POST")
def card_detail(request, body=None, *, token):
    if body is not None:
        return _post(request.user, body, PlantCard, update_card, token)
    if "section" in request.GET:
        card = PlantCard.objects.only("pk").filter(token=token).first()
        return _next(card, request) if card else _missing()
    card = _cards().filter(token=token).first()
    return JsonResponse(_detail(card, request.user)) if card else _missing()


@staff_api("GET", "POST")
def batches(request, body=None):
    if body is not None:
        return _post(request.user, body, PlantBatch, create_batch)
    rows = PlantBatch.objects.select_related("prepared_by").defer("note", "search_text")
    if q := key(_query(request)):
        rows = rows.filter(search_text__contains=q)
    if request.GET.get("lookup") == "1":
        hits = list(rows.order_by("-pk")[:13])
        return JsonResponse({"rows": [
            {"id": b.pk, "code": b.code, "title": b.title, "prepared_by": {"name": display(b.prepared_by)}}
            for b in hits[:12]
        ], "more": len(hits) > 12})
    page = _page(rows, request)
    amounts = _cost_totals("batch_id", page)
    counts = PlantCard.objects.filter(batch_id__in=[b.pk for b in page]).values("batch_id").annotate(n=Count("pk"))
    by_batch = {row["batch_id"]: row["n"] for row in counts}
    return _results(page, [
        {"id": b.pk, "code": b.code, "title": b.title, "date": b.date, "prepared_by": {"name": display(b.prepared_by)},
         "card_count": by_batch.get(b.pk, 0), "cost_total": _money(amounts.get(b.pk))} for b in page
    ])


@staff_api("GET")
def batch_detail(request, *, pk):
    if not 0 < pk < 2**63:
        return _missing()
    if "section" in request.GET:
        row = PlantBatch.objects.only("pk").filter(pk=pk).first()
        return _next(row, request) if row else _missing()
    row = PlantBatch.objects.select_related("created_by", "prepared_by").filter(pk=pk).first()
    return JsonResponse(_batch_detail(row)) if row else _missing()


@staff_api("GET")
def options(request):
    users = get_user_model().objects.filter(is_staff=True, is_active=True).only(
        "pk", "username", "last_name", "first_name",
    ).order_by("last_name", "first_name", "username")
    return JsonResponse({
        "statuses": [{"id": k, "name": v} for k, v in PlantCard.Status.choices],
        "kinds": [{"id": k, "name": v} for k, v in PlantCost.Kind.choices],
        "users": [_person(u) for u in users], "today": timezone.localdate(), "user": request.user.pk,
    })


@staff_api("GET")
def movements(request):
    rows = free_movements().select_related("lot")
    if since := request.GET.get("since"):
        try:
            first_day = date.fromisoformat(since)
            if first_day.isoformat() != since:
                raise ValueError
        except ValueError:
            return JsonResponse({"error": "Проверьте начальную дату списаний."}, status=400)
        rows = rows.filter(actual_day__gte=first_day)
    if q := _query(request):
        clause = lot_match(q, "lot__")
        if q.isascii() and q.isdecimal() and len(q) <= 19 and int(q) < 2**63:
            clause |= Q(pk=int(q))
        rows = rows.filter(clause)
    hits = list(rows.order_by("-actual_day", "-pk")[:41])
    return JsonResponse({"more": len(hits) > 40, "rows": [{
        "id": row.pk, "title": row.lot.name, "unit": row.lot.unit, "quantity": row.qty,
        "code": row.lot.code, "date": row.actual_day,
    } for row in hits[:40]]})


@staff_api("POST")
def costs(request, body):
    return _post(request.user, body, PlantCost, create_cost)
