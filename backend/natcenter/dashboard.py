"""Сводка для одного экрана без скрытой страницы журнала."""
from django.core.exceptions import ValidationError
from django.http import JsonResponse
from django.utils import timezone

from api.access import staff_api
from lab.models import lead
from . import goals, progress, statistics


@staff_api("GET")
def dashboard(request):
    if not lead(request.user):
        return JsonResponse({"error": "Статистика доступна только руководителям."}, status=403)
    try:
        start, end = statistics._bounds(request.GET)
    except ValidationError as exc:
        return JsonResponse({"error": exc.messages[0]}, status=400)

    today = timezone.localdate()
    rows, teams, totals, work = statistics.dashboard_activity(start, end)
    result = {
        "stats": {
            "today": today, "timezone": timezone.get_current_timezone_name(),
            "start": request.GET.get("start", ""), "end": request.GET.get("end", ""),
            "rows": rows, "teams": teams, "totals": totals,
        },
        "work": work,
        "progress": progress.snapshot(start, end),
    }
    # Смена периода не влияет на выбранный год в карточке плана.
    if request.GET.get("plan") != "0":
        result["plan"] = goals.plan_for_year(today.year)
    return JsonResponse(result)
