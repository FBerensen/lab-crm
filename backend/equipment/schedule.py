"""Расписание в часовом поясе лаборатории. Фильтруем до разбиения на страницы."""
from datetime import date, datetime, time, timedelta

from django.core.paginator import Paginator
from django.http import JsonResponse
from django.utils.timezone import get_current_timezone_name, localtime, make_aware, now as current_time

from .models import Instrument, InstrumentBooking


def schedule(request):
    params = request.GET
    section = params.get("section")
    if section is not None and section not in Instrument.Section.values:
        return JsonResponse({"error": "Выберите раздел расписания."}, status=400)

    now = localtime(current_time())
    today = now.date()
    day = params.get("day")
    rows = InstrumentBooking.objects.all()
    if day:
        try:
            if day in ("today", "tomorrow"):
                selected = today + timedelta(days=int(day == "tomorrow"))
            else:
                selected = date.fromisoformat(day)
                if selected.isoformat() != day:
                    raise ValueError
            # Включаем переход через полночь. Окончание ровно в 00:00 относится к предыдущим суткам.
            start = make_aware(datetime.combine(selected, time.min))
            stop = start + timedelta(days=1)
            if selected.year in (1, 9999):
                raise ValueError
        except (ValueError, OverflowError):
            return JsonResponse({"error": "Укажите дату в формате ГГГГ-ММ-ДД."}, status=400)
        rows = rows.filter(start_time__lt=stop, end_time__gt=start)
    else:
        selected = None
        rows = rows.filter(end_time__gt=now)

    instruments = {i.pk: i for i in Instrument.objects.all()}
    allowed = [pk for pk, item in instruments.items() if not section or item.section == section]
    instrument = params.get("instrument")
    if instrument is not None:
        if not instrument.isascii() or not instrument.isdecimal() or len(instrument) > 19 or int(instrument) not in allowed:
            return JsonResponse({"error": "Прибор отсутствует в этом разделе."}, status=400)
        allowed = [int(instrument)]
    rows = rows.filter(instrument_id__in=allowed).select_related("user").only(
        "instrument_id", "start_time", "end_time", "purpose",
        "user__first_name", "user__last_name", "user__username",
    ).order_by("start_time", "pk")
    page = params.get("page", "1")
    if not page.isascii() or not page.isdecimal() or len(page) > 9 or int(page) < 1:
        return JsonResponse({"error": "Проверьте номер страницы."}, status=400)
    pager = Paginator(rows, 20 if section else 100)
    current = pager.get_page(page)
    return JsonResponse({
        "sections": [{"id": key, "name": label} for key, label in Instrument.Section.choices],
        "instruments": [
            {
                "id": i.pk, "section": i.section, "name": i.name, "code": i.code,
                "room": i.room or "—", "kind": i.get_kind_display(),
                "gradient_axis": i.gradient_axis, "gradient_label": i.get_gradient_axis_display(),
                "status": i.status, "status_label": i.get_status_display(), "notes": i.notes,
            } for i in instruments.values()
        ],
        "bookings": [
            {
                "id": b.pk, "instrument_id": b.instrument_id, "instrument": instruments[b.instrument_id].name,
                "user": b.user.username, "name": b.user.get_full_name() or b.user.username,
                "mine": b.user_id == request.user.pk,
                "start_time": localtime(b.start_time).isoformat(),
                "end_time": localtime(b.end_time).isoformat(), "purpose": b.purpose,
            } for b in current
        ],
        "page": current.number, "pages": pager.num_pages, "total": pager.count,
        "time_zone": get_current_timezone_name(), "now": now.isoformat(),
        "day": selected, "today": today, "tomorrow": today + timedelta(days=1),
    })
