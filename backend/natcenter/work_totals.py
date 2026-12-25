"""Журнал суммарных записей Наццентра, отдельно от отметок по образцам."""
import json
from collections import defaultdict
from datetime import date
from itertools import groupby
from operator import itemgetter
from uuid import UUID

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.core.signing import Signer
from django.db import IntegrityError, connection, transaction
from django.db.models import Prefetch, Q
from django.http import JsonResponse
from django.utils import timezone
from django.utils.crypto import constant_time_compare

from api.access import staff_api
from lab.models import lead
from .models import NatCenterStageEvent, NatCenterWorkTotal as WorkTotal
from .registration import _text
from .tracking import _eligible

Stage = NatCenterStageEvent.Stage


def _day(raw):
    try:
        value = date.fromisoformat(raw)
        if value.isoformat() != raw:
            raise ValueError
        return value
    except (ValueError, TypeError) as exc:
        raise ValidationError("Укажите дату в формате ГГГГ-ММ-ДД.") from exc


def _request_id(raw):
    try:
        if not isinstance(raw, str):
            raise ValueError
        value = UUID(raw)
        if value.version != 4 or str(value) != raw.lower():
            raise ValueError
        return value
    except ValueError as exc:
        raise ValidationError("Нужен уникальный идентификатор запроса UUID v4.") from exc


def _participants(user, body):
    team = body.get("team_ids", [])
    include_author = body.get("actor_participated", True)
    if (type(include_author) is not bool or not isinstance(team, list) or len(team) > 100
            or any(type(pk) is not int or not 0 < pk < 2**63 for pk in team)
            or len(set(team)) != len(team) or user.pk in team):
        raise ValidationError("Проверьте состав команды. Укажите каждого коллегу один раз.")
    if not include_author and not team:
        raise ValidationError("Выберите хотя бы одного исполнителя.")
    return set(team) | ({user.pk} if include_author else set())


def _conflict_response(entry, participants, token):
    # Фильтрация в том же JOIN возвращает только общих исполнителей, без
    # остальных коллег из исходной записи. Сумму показываем раз за запись.
    overlaps = (
        WorkTotal.objects.filter(
            worked_on=entry.worked_on, stage=entry.stage, removed_at__isnull=True,
            participants__pk__in=participants,
        )
        .exclude(pk=entry.pk)
        .order_by("pk", "participants__username")
        .values_list("pk", "actor__username", "quantity", "participants__username")
    )
    conflicts = []
    for pk, actor, quantity, person in overlaps:
        if not conflicts or conflicts[-1]["id"] != pk:
            conflicts.append({"id": pk, "actor": actor, "quantity": quantity, "participants": []})
        conflicts[-1]["participants"].append(person)
    if not conflicts:
        return None

    # После предупреждения можно добавить пояснение и получить новый UUID.
    # Изменение состава, количества или списка пересечений требует новой сверки.
    payload = [
        entry.actor_id, entry.worked_on.isoformat(), entry.stage, entry.quantity,
        sorted(participants), [row["id"] for row in conflicts],
    ]
    signature = Signer(salt="natcenter.additional-work").signature(json.dumps(payload))
    if entry.comment and isinstance(token, str) and constant_time_compare(signature, token):
        return None
    return JsonResponse({
        "code": "already_recorded",
        "error": "По этому этапу за выбранный день уже есть запись с участием кого-то из команды. "
                 "Если это дополнительная работа, поясните её в комментарии и подтвердите.",
        "conflicts": conflicts,
        "token": signature,
    }, status=409)


def _create(user, body):
    request_id = _request_id(body.get("request_id"))
    participants = _participants(user, body)
    worked_on = _day(body.get("worked_on"))
    if worked_on > timezone.localdate():
        raise ValidationError("Дата работы не может быть позже сегодняшнего дня.")
    stage, quantity = body.get("stage"), body.get("quantity")
    if stage not in Stage.values:
        raise ValidationError("Выберите этап работы.")
    if type(quantity) is not int or not 1 <= quantity <= 1_000_000:
        raise ValidationError("Количество должно быть целым числом от 1 до 1 000 000.")
    fields = {
        "actor_id": user.pk, "worked_on": worked_on, "stage": stage, "quantity": quantity,
        "comment": _text(body.get("comment", ""), "Комментарий", 500, required=False),
    }
    # Уникальный request_id защищает и от двух одновременных отправок.
    try:
        with transaction.atomic():
            # В SQLite первая операция записи сериализует конкурирующие запросы.
            entry = WorkTotal.objects.create(request_id=request_id, **fields)
            if connection.features.has_select_for_no_key_update:
                # На PostgreSQL фиксируем общий порядок блокировки даже для разных
                # составов. NO KEY UPDATE совместим с проверкой внешних ключей.
                list(get_user_model().objects.select_for_update(no_key=True)
                     .filter(pk__in=participants).order_by("pk").values_list("pk", flat=True))
            others = participants - {user.pk}
            if others and _eligible(user).filter(pk__in=others).count() != len(others):
                raise ValidationError("Выберите действующих сотрудников из списка.")
            conflict = _conflict_response(entry, participants, body.get("additional_token"))
            if conflict is not None:
                transaction.set_rollback(True)
                return conflict
            entry.participants.add(*participants)
        created = True
    except IntegrityError:
        entry = WorkTotal.objects.filter(request_id=request_id).first()
        if entry is None:
            raise
        if (any(getattr(entry, key) != value for key, value in fields.items())
                or set(entry.participants.values_list("pk", flat=True)) != participants):
            return JsonResponse({"error": "Этот идентификатор уже использован для другой записи."}, status=409)
        created = False
    return JsonResponse({"created": created, "id": entry.pk, "quantity": entry.quantity},
                        status=201 if created else 200)


def _remove(user, body):
    pk = body["remove"]
    if len(body) != 1 or type(pk) is not int or not 0 < pk < 2**63:
        raise ValidationError("Выберите запись для снятия.")
    records = WorkTotal.objects.filter(pk=pk)
    if not lead(user):
        records = records.filter(actor=user)
        if not records.exists():
            return JsonResponse({"error": "Снять запись может автор или руководитель."}, status=403)
    updated = records.filter(removed_at__isnull=True).update(removed_at=timezone.now(), removed_by=user)
    if not updated and not records.exists():
        return JsonResponse({"error": "Запись не найдена."}, status=404)
    return JsonResponse({"removed": True, "id": pk})


class VolumeSummary:
    """Объём учитывается один раз для каждого состава, независимо от числа исполнителей."""

    def __init__(self):
        empty = dict.fromkeys([*Stage.values, "done"], 0)
        self.totals = empty.copy()
        self.teams = defaultdict(empty.copy)

    def add(self, members, stage, quantity):
        for counts in (self.totals, self.teams[members]):
            counts[stage] += quantity
            counts["done"] += quantity

    def ordered_teams(self, username=str):
        ordered = [
            {"members": sorted(map(username, members)), **values}
            for members, values in self.teams.items()
        ]
        ordered.sort(key=lambda row: (-row["done"], row["members"]))
        return ordered


def _summary(records):
    summary = VolumeSummary()
    # Одна строка JOIN на исполнителя. Начисляем количество один раз за запись,
    # в том числе если её внёс сотрудник, который сам не участвовал в работе.
    active = (
        records.filter(removed_at__isnull=True)
        .order_by("pk")
        .values_list("pk", "stage", "quantity", "participants__username")
        .iterator()
    )
    for (_, stage, quantity), rows in groupby(active, key=itemgetter(0, 1, 2)):
        members = frozenset(row[3] for row in rows if row[3] is not None)
        summary.add(members, stage, quantity)
    return summary.totals, summary.ordered_teams()


def _list(request):
    supervisor = lead(request.user)
    records = WorkTotal.objects.all()
    if not supervisor or request.GET.get("mine") == "1":
        shared = request.user.natcenter_work_totals.values("pk")
        records = records.filter(Q(actor=request.user) | Q(pk__in=shared))
    try:
        start = _day(request.GET["start"]) if request.GET.get("start") else None
        end = _day(request.GET["end"]) if request.GET.get("end") else None
    except ValidationError as exc:
        return JsonResponse({"error": exc.messages[0]}, status=400)
    if start and end and start > end:
        return JsonResponse({"error": "Дата начала не может быть позже даты окончания."}, status=400)
    if start:
        records = records.filter(worked_on__gte=start)
    if end:
        records = records.filter(worked_on__lte=end)

    totals, teams = _summary(records)
    people = get_user_model().objects.only("username")
    records = records.select_related("actor").prefetch_related(Prefetch("participants", queryset=people))
    page = Paginator(records, 25).get_page(request.GET.get("page"))
    rows = [{
        "id": entry.pk, "stage": entry.stage, "quantity": entry.quantity,
        "worked_on": entry.worked_on, "comment": entry.comment,
        "actor": entry.actor.get_username(),
        "participants": sorted(person.get_username() for person in entry.participants.all()),
        "at": timezone.localtime(entry.created_at).isoformat(),
        "can_remove": entry.removed_at is None and (supervisor or entry.actor_id == request.user.pk),
        "removed": entry.removed_at is not None,
    } for entry in page]
    return JsonResponse({
        "rows": rows, "page": page.number, "pages": page.paginator.num_pages, "total": page.paginator.count,
        "totals": totals, "teams": teams,
    })


@staff_api("GET", "POST", natcenter=True)
def journal(request, body=None):
    if request.method == "GET":
        return _list(request)
    if "remove" in body:
        return _remove(request.user, body)
    return _create(request.user, body)
