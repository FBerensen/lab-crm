"""Личный список отметок за календарный день по времени лаборатории."""
from datetime import date

from django.core.paginator import Paginator
from django.db.models import Q
from django.http import JsonResponse
from django.utils import timezone

from api.access import staff_api

from . import tracking
from .models import NatCenterStageEvent


def _personal_row(event):
    batch = event.batch
    accession = batch.accession
    return {
        **tracking._event_data(event),
        "id": event.pk,
        "code": batch.display_code,
        "crop": accession.crop if accession else batch.crop,
        "catalog_number": accession.catalog_number if accession else "",
        "variety": accession.variety if accession else "",
    }


@staff_api("GET", natcenter=True)
def my_marks(request):
    raw = request.GET.get("date", timezone.localdate().isoformat())
    try:
        day = date.fromisoformat(raw)
        if day.isoformat() != raw:
            raise ValueError
    except ValueError:
        return JsonResponse({"error": "Укажите дату в формате ГГГГ-ММ-ДД."}, status=400)

    # Подзапрос не дублирует строки автора, если в команде несколько коллег.
    shared = request.user.natcenter_team_events.filter(status=NatCenterStageEvent.Status.DONE)
    events = (
        NatCenterStageEvent.objects.filter(
            Q(actor=request.user) | Q(pk__in=shared), worked_on=day,
        )
        .select_related("actor", "batch__sample", "batch__accession")
        .prefetch_related("teammates")
        .order_by("-recorded_at", "-pk")
    )
    # Даже если запись заполнил коллега, участник сразу видит её у себя.
    reports = request.user.natcenter_work_totals.filter(
        worked_on=day, removed_at__isnull=True,
    ).select_related("actor")
    volumes = [
        {"id": item.pk, "actor": item.actor.get_username(), "stage": item.stage, "quantity": item.quantity}
        for item in reports[:6]
    ]
    credited = bool(volumes) or events.filter(
        Q(actor=request.user, actor_participated=True) | Q(pk__in=shared),
        current=True, status=NatCenterStageEvent.Status.DONE,
    ).exists()
    page = Paginator(events, 25).get_page(request.GET.get("page"))
    return JsonResponse({
        "date": day, "credited": credited, "volumes": volumes[:5], "more_volumes": len(volumes) > 5,
        "timezone": timezone.get_current_timezone_name(),
        "rows": [_personal_row(event) for event in page],
        "page": page.number,
        "pages": page.paginator.num_pages,
        "total": page.paginator.count,
    })
