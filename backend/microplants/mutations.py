"""Команды реестра. Повторный UID возвращает результат той же операции."""
import hashlib
import json
import re
import unicodedata
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from uuid import UUID

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone

from lab.models import Movement, lead
from .models import PlantBatch, PlantCard, PlantCost, PlantEvent


class Conflict(Exception):
    pass


def key(text):
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def display(user):
    return user.get_full_name().strip() or user.get_username()


def _text(data, field, label, size, required=False):
    value = data.get(field, "")
    if not isinstance(value, str) or "\x00" in value or len(value.strip()) > size:
        raise ValidationError(f"Поле «{label}» должно содержать до {size} символов.")
    value = value.strip()
    if required and not value:
        raise ValidationError(f"Заполните поле «{label}».")
    return value


def _fields(data, allowed):
    if set(data) - set(allowed.split()) - {"uid"}:
        raise ValidationError("Проверьте состав отправленных полей.")


def _uuid(value):
    try:
        if not isinstance(value, str):
            raise ValueError
        return UUID(value)
    except ValueError as exc:
        raise ValidationError("Неверный идентификатор записи.") from exc


def _pk(value):
    if type(value) is not int or not 0 < value < 2**63:
        raise ValidationError("Выберите запись из списка.")
    return value


def _date(data):
    raw = data.get("date")
    try:
        day = date.fromisoformat(raw)
        if day.isoformat() != raw:
            raise ValueError
    except (ValueError, TypeError) as exc:
        raise ValidationError("Укажите дату в формате ГГГГ-ММ-ДД.") from exc
    if day > timezone.localdate():
        raise ValidationError("Дата не может быть позже сегодняшнего дня.")
    return day


def _staff(value):
    user = get_user_model().objects.filter(pk=_pk(value), is_staff=True, is_active=True).first()
    if not user:
        raise ValidationError("Выберите действующего сотрудника из списка.")
    return user


def _batch(value):
    if value is None:
        return None
    batch = PlantBatch.objects.filter(pk=_pk(value)).first()
    if not batch:
        raise ValidationError("Партия не найдена.")
    return batch


def _card(value):
    card = PlantCard.objects.filter(token=_uuid(value)).first()
    if not card:
        raise ValidationError("Исходный образец не найден.")
    return card


def _code(body, model):
    code = _text(body, "code", "Код", 80, True)
    normalized = key(code)
    if not normalized or len(normalized) > 320:
        raise ValidationError("Проверьте код.")
    if model.objects.filter(code_key=normalized).exists():
        raise Conflict("Этот код уже занят. Проверьте запись в реестре.")
    return code, normalized


def _event(user, body, title, *, card=None, batch=None, cost=None, changes=None, comment=""):
    fields = {
        "card": card, "batch": batch, "cost": cost, "actor": user, "title": title,
        "changes": changes or [], "comment": comment,
    }
    if "uid" in body:
        fields.update(uid=_uuid(body["uid"]), request_key=_fingerprint(body))
    PlantEvent.objects.create(**fields)


def _fingerprint(body):
    return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _replay(uid, user, body, target, token):
    event = PlantEvent.objects.filter(uid=uid).select_related("card", "batch", "cost").first()
    if not event:
        return None
    result = event.cost or event.card or event.batch
    if (type(result) is not target or event.actor_id != user.pk or event.request_key != _fingerprint(body)
            or (token is not None and result.token != token)):
        raise Conflict("Идентификатор уже использован для другой записи.")
    return result


def perform(user, body, target, command, *, token=None):
    uid = _uuid(body.get("uid"))
    previous = _replay(uid, user, body, target, token)
    if previous:
        return previous, False
    try:
        obj = command(user, body) if token is None else command(user, body, token)
    except (Conflict, IntegrityError) as exc:
        # Конкурирующая запись уже могла завершиться, пока ожидали блокировку.
        previous = _replay(uid, user, body, target, token)
        if previous:
            return previous, False
        if isinstance(exc, Conflict):
            raise
        raise Conflict("Запись уже добавлена или изменилась. Обновите список.") from exc
    return obj, True


@transaction.atomic
def create_batch(user, body):
    _fields(body, "code title date prepared_by note")
    code, normalized = _code(body, PlantBatch)
    title = _text(body, "title", "Название", 200, True)
    batch = PlantBatch.objects.create(
        code=code, code_key=normalized, title=title, date=_date(body), prepared_by=_staff(body.get("prepared_by")),
        created_by=user, note=_text(body, "note", "Примечание", 2000), search_text=key(f"{code} {title}"),
    )
    _event(user, body, "Зарегистрирована партия среды", batch=batch)
    return batch


def _attrs(body, creating):
    values = {}
    if creating or "owner" in body:
        values["owner"] = _staff(body.get("owner"))
    if creating or "batch" in body:
        values["batch"] = _batch(body.get("batch"))
    if creating or "status" in body:
        status = body.get("status", PlantCard.Status.ACTIVE)
        if status not in PlantCard.Status.values:
            raise ValidationError("Выберите состояние образца.")
        values["status"] = status
    if creating or "quantity" in body:
        quantity = body.get("quantity")
        minimum = 1 if creating else 0
        if type(quantity) is not int or not minimum <= quantity <= 1_000_000_000:
            raise ValidationError(f"Укажите целое количество от {minimum} до 1 000 000 000.")
        values["quantity"] = quantity
    if creating or "location" in body:
        values["location"] = _text(body, "location", "Место", 240)
    if creating or "note" in body:
        values["note"] = _text(body, "note", "Примечание", 2000)
    return values


def _search_text(card):
    return key(" ".join((card.code, card.crop, card.variety, card.catalogue, card.origin, card.location,
                         card.batch.code if card.batch_id else "", card.parent.code if card.parent_id else "")))


def _detail(field, value):
    if field == "owner":
        return f"{display(value)} · {value.get_username()}"
    if field == "batch":
        return value.code if value else ""
    if field == "status":
        return PlantCard.Status(value).label
    return str(value)


NAMES = {"owner": "Ответственный", "batch": "Партия среды", "status": "Состояние", "quantity": "Количество",
         "location": "Место", "note": "Примечание"}


@transaction.atomic
def create_card(user, body):
    _fields(body, "code crop variety catalogue origin parent date batch location owner status quantity note")
    code, normalized = _code(body, PlantCard)
    parent = _card(body["parent"]) if body.get("parent") is not None else None
    values = _attrs(body, True)
    day = _date(body)
    if parent and day < parent.date:
        raise ValidationError("Дата не может быть раньше даты исходного образца.")
    if values["batch"] and day < values["batch"].date:
        raise ValidationError("Дата партии среды позже регистрации образца.")
    card = PlantCard(
        code=code, code_key=normalized, crop=_text(body, "crop", "Культура", 160, True),
        variety=_text(body, "variety", "Сорт", 160), catalogue=_text(body, "catalogue", "Каталожный номер", 160),
        origin=_text(body, "origin", "Происхождение", 240), parent=parent, date=day, created_by=user, **values,
    )
    card.search_text = _search_text(card)
    card.save()
    initial = [{"name": NAMES[k], "before": "", "after": _detail(k, v)} for k, v in values.items() if v]
    _event(user, body, "Зарегистрирован образец", card=card, changes=initial)
    return card


@transaction.atomic
def update_card(user, body, token):
    _fields(body, "revision batch location owner status quantity note comment")
    card = PlantCard.objects.select_for_update().get(token=token)
    if user.pk not in (card.owner_id, card.created_by_id) and not lead(user):
        raise PermissionDenied
    revision = body.get("revision")
    if type(revision) is not int or card.revision != revision:
        raise Conflict("Карточка уже изменилась. Обновите её и проверьте значения.")
    comment = _text(body, "comment", "Комментарий", 2000)
    changes, updates = [], {}
    for field, new in _attrs(body, False).items():
        old = getattr(card, field)
        if new != old:
            changes.append({"name": NAMES[field], "before": _detail(field, old), "after": _detail(field, new)})
            setattr(card, field, new)
            updates[field] = new
    if not changes and not comment:
        raise ValidationError("Измените данные или добавьте комментарий.")
    card.revision += 1
    updated = PlantCard.objects.filter(pk=card.pk, revision=revision).update(
        revision=card.revision, search_text=_search_text(card), **updates,
    )
    if not updated:
        raise Conflict("Карточка изменилась. Обновите её и проверьте значения.")
    _event(user, body, "Изменена карточка" if changes else "Добавлен комментарий",
           card=card, changes=changes, comment=comment)
    return card


def _decimal(value, digits, places, label):
    if type(value) not in (str, int, float) or not re.fullmatch(
        rf"[0-9]{{1,{digits}}}(?:[.,][0-9]{{1,{places}}})?", str(value)
    ):
        raise ValidationError(f"{label} — введите неотрицательное число до {places} знаков после запятой.")
    return Decimal(str(value).replace(",", "."))


def free_movements():
    return Movement.objects.filter(kind__in=("use_free", "use_reserved", "writeoff"), plant_cost__isnull=True)


@transaction.atomic
def create_cost(user, body):
    _fields(body, "card batch date kind title quantity unit price note movement")
    if (body.get("batch") is None) == (body.get("card") is None):
        raise ValidationError("Укажите одну карточку или одну партию.")
    card = _card(body["card"]) if body.get("card") is not None else None
    batch = _batch(body.get("batch"))
    kind = body.get("kind")
    if kind not in PlantCost.Kind.values:
        raise ValidationError("Выберите категорию затрат.")
    movement = None
    if body.get("movement") is not None:
        movement = free_movements().select_related("lot").filter(pk=_pk(body["movement"])).first()
        if movement is None:
            raise Conflict("Списание недоступно или уже включено в затраты.")
        if kind != PlantCost.Kind.MATERIAL:
            raise ValidationError("Списание со склада относится к расходникам.")
        title, unit, quantity = movement.lot.name, movement.lot.unit, movement.qty
        day = movement.actual_day
    else:
        title = _text(body, "title", "Наименование", 200, True)
        unit = _text(body, "unit", "Единица учёта", 20, True)
        quantity = _decimal(body.get("quantity"), 8, 4, "Количество")
        if quantity <= 0:
            raise ValidationError("Количество должно быть положительным.")
        day = _date(body)
    if day < (card or batch).date:
        raise ValidationError("Расход не может быть раньше даты карточки или партии.")
    price = _decimal(body.get("price"), 10, 2, "Цена")
    total = (quantity * price).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    cost = PlantCost.objects.create(
        card=card, batch=batch, movement=movement, date=day, kind=kind, title=title, quantity=quantity, unit=unit,
        price=price, total=total, note=_text(body, "note", "Примечание", 2000), actor=user,
    )
    _event(user, body, "Добавлена затрата", card=card, batch=batch, cost=cost,
           comment=f"{title} · {quantity:f} {unit} · {total:.2f} ₽")
    return cost
