"""Перемещения, выдачи и возвраты общих образцов."""
from datetime import date

from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import JsonResponse
from django.urls import path
from django.utils import timezone

from api.access import staff_api
from lab.models import Sample, StoragePlace, lead
from lab.sample_projects8a import graph_lock
from lab.worklog6 import record
from natcenter.tracking import _eligible

from .custody_models import SampleCustody

Action = SampleCustody.Action
PAGE_SIZE = 15


def _person(user):
    name = user.get_full_name()
    return f"{name} ({user.username})" if name else user.username


def _row(event):
    return {
        "revision": event.revision, "action": event.action, "label": event.get_action_display(),
        "day": event.day, "created_at": event.created_at, "actor": _person(event.actor),
        "recipient": _person(event.recipient) if event.recipient_id else "",
        "source": event.source_name, "target": event.target_name, "comment": event.comment,
    }


def _state(sample, last):
    # Администратор мог поменять размещение вне паспорта, без новой записи в этом журнале.
    return {
        "revision": last.revision if last else 0,
        "place_id": sample.storage_place_id,
        "location": sample.storage_place.name if sample.storage_place_id else sample.location,
    }


def _earliest(sample, last):
    dates = (sample.received_in_lab_date, sample.sampling_date, last.day if last else None)
    return max(filter(None, dates), default=None)


def _history(request, sample, can_edit):
    events = sample.custody_events.select_related("actor", "recipient")
    before = request.GET.get("before")
    if before is not None:
        if not (1 <= len(before) <= 10 and before.isascii() and before.isdigit() and int(before) > 0):
            return JsonResponse({"error": "Некорректный номер записи."}, status=400)
        events = events.filter(revision__lt=int(before))
    rows = list(events[:PAGE_SIZE + 1])
    result = {
        "rows": [_row(event) for event in rows[:PAGE_SIZE]],
        "before": rows[PAGE_SIZE - 1].revision if len(rows) > PAGE_SIZE else None,
    }
    if before is not None:
        return JsonResponse(result)
    last = rows[0] if rows else None
    issued = last is not None and last.action == Action.ISSUE
    result.update(
        state=_state(sample, last), today=timezone.localdate(), earliest=_earliest(sample, last),
        can_edit=can_edit, issued=issued, holder=_person(last.recipient) if issued else "",
    )
    if can_edit:
        result["places"] = list(StoragePlace.objects.filter(active=True).values("id", "name"))
        if not issued:
            result["people"] = [
                {"id": u.pk, "label": _person(u)}
                for u in _eligible(request.user).only("username", "last_name", "first_name").order_by("username")
            ]
    return JsonResponse(result)


def _identifier(value):
    if type(value) is not int or not 0 < value < 2**63:
        raise ValidationError("Проверьте выбор из справочника.")
    return value


def _validate(body):
    action = body.get("action")
    if action not in Action.values:
        raise ValidationError("Выберите операцию.")
    field = "recipient" if action == Action.ISSUE else "destination"
    if body.keys() - {"action", "state", "day", "comment", field}:
        raise ValidationError("Проверьте поля операции.")
    choice = _identifier(body.get(field))
    day = date.fromisoformat(body["day"])
    if day.isoformat() != body["day"] or day > timezone.localdate():
        raise ValidationError("Укажите дату не позднее сегодняшней.")
    comment = body.get("comment", "")
    if not isinstance(comment, str) or len(comment) > 500 or "\x00" in comment:
        raise ValidationError("Проверьте комментарий. Допустимо до 500 символов.")
    return action, choice, day, comment.strip()


def _save(user, sample_id, body):
    action, choice, day, comment = _validate(body)
    recipient_id = None
    place = None
    with transaction.atomic():
        # Порядок блокировок соответствует сервису размещения с экрана склада.
        if action != Action.ISSUE:
            place = StoragePlace.objects.select_for_update().filter(pk=choice, active=True).first()
            if not place:
                raise ValidationError("Выберите доступное место хранения.")
        graph_lock()
        sample = Sample.objects.select_for_update().get(pk=sample_id)
        last = sample.custody_events.first()
        state = _state(sample, last)
        if body.get("state") != state:
            return JsonResponse({"error": "Хранение уже изменилось. Обновите журнал и проверьте данные."}, status=409)
        issued = last is not None and last.action == Action.ISSUE
        if issued != (action == Action.RETURN):
            raise ValidationError("Возврат возможен только для выданного образца. Проверьте текущий статус.")
        if action == Action.MOVE and sample.storage_place_id == choice:
            raise ValidationError("Образец уже находится в этом месте.")
        earliest = _earliest(sample, last)
        if earliest and day < earliest:
            raise ValidationError("Дата раньше поступления материала или последней операции.")
        if action == Action.ISSUE:
            if not _eligible(user).filter(pk=choice).exists():
                raise ValidationError("Выберите активного коллегу своей лаборатории.")
            recipient_id = choice
        elif issued:
            recipient_id = last.recipient_id

        sample.storage_place = place
        sample.location = place.name if place else ""
        sample.save(update_fields=["storage_place", "location"])
        event = SampleCustody.objects.create(
            sample=sample, revision=state["revision"] + 1, action=action, day=day,
            source_name=state["location"], target_name=sample.location,
            actor=user, recipient_id=recipient_id, comment=comment,
        )
        record(user, sample, {
            "действие": event.get_action_display(), "запись": event.pk, "дата": day,
            "было": event.source_name, "стало": event.target_name, "получатель": recipient_id,
        })
    return JsonResponse({"revision": event.revision}, status=201)


@staff_api("GET", "POST")
def custody(request, body=None, *, sample_id):
    if not 0 < sample_id < 2**63:
        return JsonResponse({"error": "Образец не найден."}, status=404)
    can_edit = lead(request.user) or request.user.has_perm("lab.change_sample")
    try:
        if request.method == "POST":
            if not can_edit:
                return JsonResponse({"error": "Для перемещения нужны права на изменение образца."}, status=403)
            return _save(request.user, sample_id, body)
        sample = Sample.objects.select_related("storage_place").get(pk=sample_id)
        return _history(request, sample, can_edit)
    except Sample.DoesNotExist:
        return JsonResponse({"error": "Образец не найден."}, status=404)


urlpatterns = [path("", custody, name="sample_custody")]
