"""Сводка Наццентра по авторам регистраций и отметок."""
from collections import defaultdict
from datetime import date, datetime, time, timezone as dt_timezone
from itertools import groupby
from operator import itemgetter

from django.contrib.auth import get_user_model
from django.db.models import Count
from django.http import JsonResponse
from django.utils import timezone

from api.access import staff_api
from lab.models import lead

from .models import NatCenterBatch, NatCenterStageEvent as Event, NatCenterWorkTotal


def _bound(raw, clock):
    if not raw:
        return None
    day = date.fromisoformat(raw)
    if day.isoformat() != raw:
        raise ValueError
    # Переводим границы местных суток, а не каждую запись в таблице.
    return timezone.make_aware(datetime.combine(day, clock)).astimezone(dt_timezone.utc)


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


def _add_work_days(days, by_person, totals, first, last):
    # Даты из общих записей объединяем с датами из карточек. Количества
    # остаются в отдельной сводке, а внесший запись не всегда исполнитель.
    reports = NatCenterWorkTotal.objects.filter(removed_at__isnull=True, participants__isnull=False)
    reports = _period(reports, "worked_on", first, last)
    pairs = reports.order_by().values_list("participants__pk", "worked_on").distinct()
    for person, day in pairs.iterator():
        days[person].add(day)
    for person, dates in days.items():
        by_person[person]["work_days"] = len(dates)
        totals["work_days"] += len(dates)


def _counts(start, end):
    stages = {**dict.fromkeys(Event.Stage.values, 0), "done": 0, "samples": 0}
    empty = {**stages, "registered": 0, "team": 0, "failed": 0, "removed": 0, "work_days": 0}
    totals = empty.copy()
    by_person = defaultdict(empty.copy)
    by_team = defaultdict(stages.copy)
    days = defaultdict(set)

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

    _add_work_days(days, by_person, totals, first, last)
    users = get_user_model().objects.only("username", "first_name", "last_name").in_bulk(by_person)
    rows = [
        {"id": pk, "username": user.get_username(), "name": user.get_full_name(), **by_person[pk]}
        for pk, user in users.items()
    ]
    rows.sort(key=lambda row: (-row["done"], row["username"]))
    teams = [
        {"members": sorted(users[pk].get_username() for pk in members), **counts}
        for members, counts in by_team.items()
    ]
    teams.sort(key=lambda row: (-row["done"], row["members"]))
    return rows, teams, totals


@staff_api("GET")
def summary(request):
    if not lead(request.user):
        return JsonResponse({"error": "Статистика доступна только руководителям."}, status=403)

    start = request.GET.get("start", "")
    end = request.GET.get("end", "")
    try:
        lower = _bound(start, time.min)
        upper = _bound(end, time.max)
    except (ValueError, OverflowError):
        return JsonResponse({"error": "Укажите даты в формате ГГГГ-ММ-ДД."}, status=400)
    if lower and upper and lower > upper:
        return JsonResponse({"error": "Дата начала не может быть позже даты окончания."}, status=400)

    rows, teams, totals = _counts(lower, upper)
    return JsonResponse({
        "today": timezone.localdate(), "timezone": timezone.get_current_timezone_name(),
        "start": start, "end": end, "rows": rows, "teams": teams, "totals": totals,
    })
