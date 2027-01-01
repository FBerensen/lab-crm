"""Расписание в часовом поясе лаборатории. Фильтруем до разбиения на страницы."""
from datetime import date, datetime, time, timedelta

from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db.models import Max, Q
from django.http import JsonResponse
from django.utils.timezone import get_current_timezone_name, localtime, make_aware, now as current_time

from .models import Instrument, InstrumentBooking, InstrumentService


def _service_query():
    return Instrument.objects.filter(service_required=True).annotate(last=Max("services__performed_on"))


def service_due_count():
    deadline = localtime().date() - InstrumentService.PERIOD
    return _service_query().filter(Q(last__isnull=True) | Q(last__lte=deadline)).count()


def _service_summary(today, page):
    cards = []
    for instrument in _service_query():
        due = instrument.last + InstrumentService.PERIOD if instrument.last else None
        cards.append({
            "id": instrument.pk, "name": instrument.name, "code": instrument.code,
            "last": instrument.last, "next": due, "due": due is None or today >= due,
        })
    records = InstrumentService.objects.select_related("performed_by", "instrument").only(
        "performed_on", "instrument__name", "instrument__code",
        "performed_by__username", "performed_by__first_name", "performed_by__last_name",
    )
    history = Paginator(records, 8).get_page(page)
    return {
        "cards": cards, "page": history.number, "pages": history.paginator.num_pages,
        "records": [
            {"id": item.pk, "date": item.performed_on, "instrument": item.instrument.name, "code": item.instrument.code,
             "actor": item.performed_by.get_full_name() or item.performed_by.username}
            for item in history
        ],
    }


def schedule_update(request, body, parse_time):
    instrument_id = body.get("instrument_id")
    activity = body.get("activity", "")
    if "action" in body and body["action"] != "service":
        raise ValidationError("Неизвестное действие.")
    if not activity or "action" in body:
        if type(instrument_id) is not int or not 0 < instrument_id < 2**63:
            raise ValidationError("Выберите прибор.")
    if body.get("action") == "service":
        if set(body) != {"action", "instrument_id", "performed_on"}:
            raise ValidationError("Проверьте поля отметки.")
        if not Instrument.objects.filter(pk=instrument_id, service_required=True).exists():
            raise ValidationError("Для прибора не включён журнал регламентных работ.")
        try:
            performed_on = date.fromisoformat(body["performed_on"])
            if performed_on.isoformat() != body["performed_on"] or performed_on > localtime(current_time()).date():
                raise ValueError
        except (ValueError, TypeError):
            raise ValidationError("Дата выполнения должна быть не позднее сегодняшней.") from None
        entry, created = InstrumentService.objects.get_or_create(
            instrument_id=instrument_id, performed_on=performed_on, defaults={"performed_by": request.user},
        )
        return JsonResponse({"id": entry.pk, "created": created}, status=201 if created else 200)

    if not isinstance(activity, str) or (activity and activity not in InstrumentBooking.Activity.values):
        raise ValidationError("Выберите вид работы.")
    if activity and instrument_id is not None:
        raise ValidationError("Для вида работы прибор не выбирают.")
    checklist = body.get("checklist", [])
    if not isinstance(checklist, list):
        raise ValidationError("Проверьте отметки наличия.")
    purpose = body.get("purpose", "")
    if not isinstance(purpose, str) or not (purpose.strip() or activity):
        raise ValidationError("Укажите цель записи.")
    booking = InstrumentBooking.objects.create(
        instrument_id=instrument_id, activity=activity, user=request.user, checklist=checklist,
        start_time=parse_time(body.get("start_time")), end_time=parse_time(body.get("end_time")),
        purpose=purpose.strip() or InstrumentBooking.Activity(activity).label,
    )
    return JsonResponse({"id": booking.pk, "status": "booked"}, status=201)


def schedule(request):
    params = request.GET
    section = params.get("section")
    if section is not None and section not in Instrument.Section.values:
        return JsonResponse({"error": "Выберите раздел расписания."}, status=400)

    now = localtime(current_time())
    today = now.date()
    day = params.get("day")
    # Диапазон ограничен неделей. Без day сохраняем режим ближайших броней.
    span = params.get("days", "1")
    if span not in ("1", "2", "3", "4", "5", "6", "7") or ("days" in params and not day):
        return JsonResponse({"error": "Выберите дату и период от 1 до 7 дней."}, status=400)
    days = int(span)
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
            stop = start + timedelta(days=days)
            if selected.year == 1 or stop.year == 9999:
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
    activity = params.get("activity")
    if activity is not None:
        if (instrument is not None or section not in (None, Instrument.Section.EXTRACTION)
                or activity not in InstrumentBooking.Activity.values):
            return JsonResponse({"error": "Выберите вид работы в разделе выделения."}, status=400)
        rows = rows.filter(activity=activity)
    elif section or instrument:
        scope = Q(instrument_id__in=allowed)
        if section == Instrument.Section.EXTRACTION and not instrument:
            scope |= Q(instrument__isnull=True)
        rows = rows.filter(scope)
    rows = rows.select_related("user").only(
        "instrument_id", "activity", "checklist", "start_time", "end_time", "purpose",
        "user__first_name", "user__last_name", "user__username",
    ).order_by("start_time", "pk")
    page = params.get("page", "1")
    if not page.isascii() or not page.isdecimal() or len(page) > 9 or int(page) < 1:
        return JsonResponse({"error": "Проверьте номер страницы."}, status=400)
    pager = Paginator(rows, 20 if section and days == 1 else 100)
    current = pager.get_page(page)
    service_page = params.get("service_page", "1")
    if not service_page.isascii() or not service_page.isdecimal() or len(service_page) > 9 or int(service_page) < 1:
        return JsonResponse({"error": "Проверьте номер страницы журнала работ."}, status=400)
    return JsonResponse({
        "sections": [{"id": key, "name": label} for key, label in Instrument.Section.choices],
        "activities": [{"id": key, "name": label} for key, label in InstrumentBooking.Activity.choices],
        "supplies": [{"id": key, "name": label} for key, label in InstrumentBooking.Supply.choices],
        "service": _service_summary(today, service_page) if section == Instrument.Section.OTHER else None,
        "instruments": [
            {
                "id": i.pk, "section": i.section, "name": i.name, "code": i.code,
                "room": i.room or "—", "kind": i.get_kind_display(),
                "gradient_axis": i.gradient_axis, "gradient_label": (
                    "Обозначения осей 1–12 и A–H" if i.code == "EPP-NEW" else i.get_gradient_axis_display()
                ),
                "status": i.status, "status_label": i.get_status_display(), "notes": i.notes,
            } for i in instruments.values()
        ],
        "bookings": [
            {
                "id": b.pk, "instrument_id": b.instrument_id,
                "instrument": instruments[b.instrument_id].name if b.instrument_id else None,
                "activity": b.activity, "activity_name": b.get_activity_display() if b.activity else None,
                "checklist": b.checklist,
                "user": b.user.username, "name": b.user.get_full_name() or b.user.username,
                "mine": b.user_id == request.user.pk,
                "start_time": localtime(b.start_time).isoformat(),
                "end_time": localtime(b.end_time).isoformat(), "purpose": b.purpose,
            } for b in current
        ],
        "page": current.number, "pages": pager.num_pages, "total": pager.count,
        "time_zone": get_current_timezone_name(), "now": now.isoformat(),
        "day": selected, "days": days, "today": today, "tomorrow": today + timedelta(days=1),
    })
