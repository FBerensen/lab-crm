"""Сводка Наццентра по авторам регистраций и отметок."""
from collections import defaultdict
from datetime import date, datetime, time, timezone as dt_timezone
from itertools import groupby
from operator import itemgetter

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db.models import Count, F, Prefetch, Q, Value
from django.http import JsonResponse
from django.utils import timezone

from api.access import staff_api
from lab.models import lead

from .models import NatCenterBatch, NatCenterStageEvent as Event, NatCenterWorkTotal
from .work_totals import VolumeSummary


def _bound(raw, clock):
    if not raw:
        return None
    day = date.fromisoformat(raw)
    if day.isoformat() != raw:
        raise ValueError
    # Переводим границы местных суток, а не каждую запись в таблице.
    return timezone.make_aware(datetime.combine(day, clock)).astimezone(dt_timezone.utc)


def _bounds(params):
    try:
        start = _bound(params.get("start"), time.min)
        end = _bound(params.get("end"), time.max)
    except (ValueError, OverflowError) as exc:
        raise ValidationError("Укажите даты в формате ГГГГ-ММ-ДД.") from exc
    if start and end and start > end:
        raise ValidationError("Дата начала не может быть позже даты окончания.")
    return start, end


def _period(queryset, field, start, end):
    if start:
        queryset = queryset.filter(**{field + "__gte": start})
    if end:
        queryset = queryset.filter(**{field + "__lte": end})
    return queryset


def _completed_batches(events):
    # На каждом этапе у образца не более одной действующей отметки. В памяти
    # держим один образец, даже если сотрудник работал в нескольких командах.
    rows = (
        events.filter(current=True, status=Event.Status.DONE)
        .order_by("batch_id")
        .values_list("batch_id", "stage", "worked_on", "actor_id", "actor_participated", "teammates__pk")
        .iterator()
    )
    for _, batch in groupby(rows, key=itemgetter(0)):
        stages = defaultdict(set)
        for _, stage, day, author, participated, partner in batch:
            if participated:
                stages[stage, day].add(author)
            if partner is not None:
                stages[stage, day].add(partner)
        if stages:
            yield stages


def _credit(counts, stage, shared=False):
    counts[stage] += 1
    counts["done"] += 1
    if shared:
        counts["team"] += 1


def _add_reports(days, by_person, totals, first, last, volumes):
    # Личный объём учитываем только при одном исполнителе. Ни один объём
    # не входит в количество этапов и образцов по карточкам.
    reports = NatCenterWorkTotal.objects.filter(removed_at__isnull=True)
    rows = (
        _period(reports, "worked_on", first, last)
        .order_by("pk")
        .values_list("pk", "stage", "quantity", "worked_on", "participants__pk")
        .iterator()
    )
    for (_, stage, quantity, day), group in groupby(rows, key=itemgetter(0, 1, 2, 3)):
        members = frozenset(row[4] for row in group if row[4] is not None)
        if volumes is not None:
            volumes.add(members, stage, quantity)
        field = "volume_team" if len(members) > 1 else "volume_solo"
        for person in members:
            by_person[person][field][stage] += quantity
            days[person].add(day)
    for person, dates in days.items():
        by_person[person]["work_days"] = len(dates)
        totals["work_days"] += len(dates)


def _counts(start, end):
    return _activity(start, end, volumes=None)[:3]


def dashboard_activity(start, end):
    """Сводка и объёмы без повторного чтения журнала и списка исполнителей."""
    return _activity(start, end, volumes=VolumeSummary())


def _activity(start, end, volumes):
    stages = {**dict.fromkeys(Event.Stage.values, 0), "done": 0, "samples": 0}
    empty = {**stages, "registered": 0, "team": 0, "failed": 0, "removed": 0, "work_days": 0}
    totals = empty.copy()

    def new_person():
        return {
            **empty,
            "solo_stages": dict.fromkeys(Event.Stage.values, 0),
            "volume_solo": dict.fromkeys(Event.Stage.values, 0),
            "volume_team": dict.fromkeys(Event.Stage.values, 0),
        }

    by_person = defaultdict(new_person)
    by_team = defaultdict(stages.copy)
    days = defaultdict(set)
    solo_dates = defaultdict(lambda: {stage: set() for stage in Event.Stage.values})

    # Считаем регистрации и попытки отдельно: соединение через пользователя
    # перемножило бы строки. Записи без известного автора не приписываем никому.
    registrations = NatCenterBatch.objects.filter(registered_by__isnull=False)
    registrations = _period(registrations, "created_at", start, end)
    for author, count in registrations.order_by().values_list("registered_by_id").annotate(n=Count("pk")):
        by_person[author]["registered"] = count
        totals["registered"] += count

    first = timezone.localdate(start) if start else None
    last = timezone.localdate(end) if end else None
    events = _period(Event.objects.all(), "worked_on", first, last)
    attempts = events.filter(status__in=[Event.Status.FAILED, Event.Status.PENDING])
    for author, status, count in attempts.order_by().values_list("actor_id", "status").annotate(n=Count("pk")):
        key = "failed" if status == Event.Status.FAILED else "removed"
        by_person[author][key] = count
        totals[key] += count

    for batch in _completed_batches(events):
        people, teams = set(), set()
        for (stage, day), members in batch.items():
            shared = len(members) > 1
            _credit(totals, stage, shared)
            for person in members:
                _credit(by_person[person], stage, shared)
                days[person].add(day)
                if not shared:
                    by_person[person]["solo_stages"][stage] += 1
                    solo_dates[person][stage].add(day)
            people.update(members)
            if shared:
                team = frozenset(members)
                _credit(by_team[team], stage)
                teams.add(team)
        totals["samples"] += 1
        for person in people:
            by_person[person]["samples"] += 1
        for team in teams:
            by_team[team]["samples"] += 1

    _add_reports(days, by_person, totals, first, last, volumes)
    users = get_user_model().objects.only("username", "first_name", "last_name").in_bulk(by_person)
    rows = []
    for pk, user in users.items():
        dates = solo_dates[pk]
        rows.append({
            "id": pk, "username": user.get_username(), "name": user.get_full_name(), **by_person[pk],
            "solo_days": len(set().union(*dates.values())),
            "solo_stage_days": {stage: len(values) for stage, values in dates.items()},
        })
    rows.sort(key=lambda row: (-row["done"], row["username"]))
    teams = [
        {"members": sorted(users[pk].get_username() for pk in members), **counts}
        for members, counts in by_team.items()
    ]
    teams.sort(key=lambda row: (-row["done"], row["members"]))
    work = None
    if volumes is not None:
        work = {
            "totals": volumes.totals,
            "teams": volumes.ordered_teams(lambda pk: users[pk].get_username()),
        }
    return rows, teams, totals, work


@staff_api("GET")
def summary(request):
    if not lead(request.user):
        return JsonResponse({"error": "Статистика доступна только руководителям."}, status=403)

    try:
        lower, upper = _bounds(request.GET)
    except ValidationError as exc:
        return JsonResponse({"error": exc.messages[0]}, status=400)

    rows, teams, totals = _counts(lower, upper)
    return JsonResponse({
        "today": timezone.localdate(), "timezone": timezone.get_current_timezone_name(),
        "start": request.GET.get("start", ""), "end": request.GET.get("end", ""),
        "rows": rows, "teams": teams, "totals": totals,
    })


def _person_activity(user_id, stage, start, end):
    # Ищем участие в событии через подзапрос, чтобы автор командной работы
    # попал на страницу один раз независимо от количества коллег.
    shared = Event.objects.filter(teammates=user_id).order_by().values("pk")
    events = Event.objects.filter(
        Q(actor_id=user_id, actor_participated=True) | Q(pk__in=shared),
        current=True, status=Event.Status.DONE,
    )
    reports = NatCenterWorkTotal.objects.filter(participants=user_id, removed_at__isnull=True)
    if stage:
        events = events.filter(stage=stage)
        reports = reports.filter(stage=stage)
    first = timezone.localdate(start) if start else None
    last = timezone.localdate(end) if end else None
    return (
        _period(events, "worked_on", first, last),
        _period(reports, "worked_on", first, last),
    )


def _activity_row(item):
    card = isinstance(item, Event)
    batch = item.batch if card else None
    accession = batch.accession if card else None
    members = item.teammates.all() if card else item.participants.all()
    participants = {user.get_username() for user in members}
    actor = item.actor.get_username()
    if card and item.actor_participated:
        participants.add(actor)
    return {
        "worked_on": item.worked_on, "stage": item.stage, "actor": actor,
        "participants": sorted(participants), "quantity": 1 if card else item.quantity,
        "code": batch.display_code if card else "",
        "crop": batch.crop if card else "",
        "catalog_number": accession.catalog_number if accession else "",
        "variety": accession.variety if accession else "",
    }


def _activity_page(events, reports, page_number):
    # База сортирует объединённую ленту. Данные образцов и участников нужны
    # только для 12 записей выбранной страницы.
    cards = events.order_by().values("id", "worked_on", saved_at=F("recorded_at"), source=Value("card"))
    volumes = reports.order_by().values("id", "worked_on", saved_at=F("created_at"), source=Value("volume"))
    feed = cards.union(volumes, all=True).order_by("-worked_on", "-saved_at", "source", "-id")
    page = Paginator(feed, 12).get_page(page_number)
    keys = [(row["source"], row["id"]) for row in page]
    users = get_user_model().objects.only("username")
    card_page = (
        events.filter(pk__in=[pk for source, pk in keys if source == "card"])
        .select_related("actor", "batch__sample", "batch__accession")
        .prefetch_related(Prefetch("teammates", queryset=users))
    )
    volume_page = (
        reports.filter(pk__in=[pk for source, pk in keys if source == "volume"])
        .select_related("actor")
        .prefetch_related(Prefetch("participants", queryset=users))
    )
    records = {("card", item.pk): _activity_row(item) for item in card_page}
    records.update({("volume", item.pk): _activity_row(item) for item in volume_page})
    return {
        "rows": [records[key] for key in keys if key in records],
        "total": page.paginator.count, "page": page.number, "pages": page.paginator.num_pages,
    }


@staff_api("GET")
def person(request):
    if not lead(request.user):
        return JsonResponse({"error": "Статистика доступна только руководителям."}, status=403)
    try:
        user_id = int(request.GET.get("person", ""))
        if not 0 < user_id < 2**63:
            raise ValueError
    except ValueError:
        return JsonResponse({"error": "Выберите сотрудника."}, status=400)
    stage = request.GET.get("stage", "")
    if stage and stage not in Event.Stage.values:
        return JsonResponse({"error": "Выберите этап работы."}, status=400)
    try:
        lower, upper = _bounds(request.GET)
    except ValidationError as exc:
        return JsonResponse({"error": exc.messages[0]}, status=400)
    if not get_user_model().objects.filter(pk=user_id).exists():
        return JsonResponse({"error": "Сотрудник не найден."}, status=404)

    events, reports = _person_activity(user_id, stage, lower, upper)
    return JsonResponse(_activity_page(events, reports, request.GET.get("page")))
