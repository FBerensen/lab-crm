"""Этикетка хранит ссылку на один паспорт. Права доступа проверяются при открытии."""
from uuid import UUID

import qrcode
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.http import HttpResponse, JsonResponse
from django.utils import timezone
from qrcode.image.svg import SvgPathFillImage

from api.access import staff_api
from .models import PlantCard, PlantLabel, PlantLabelRun
from .mutations import Conflict, display


def _qr(request, path):
    target = settings.CRM_PUBLIC_URL + path if settings.CRM_PUBLIC_URL else request.build_absolute_uri(path)
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, border=4)
    qr.add_data(target)
    return qr


def _matrix(request, path):
    # Передаём модули, включая свободное поле, без растрового масштабирования.
    qr = _qr(request, path)
    return ["".join("1" if cell else "0" for cell in row) for row in qr.get_matrix()]


@staff_api("GET")
def qr_label(request, *, token):
    if not PlantCard.objects.filter(token=token).exists():
        return JsonResponse({"error": "Паспорт не найден."}, status=404)
    qr = _qr(request, f"/microplants/{token}")
    svg = qr.make_image(image_factory=SvgPathFillImage)
    return HttpResponse(svg.to_string(), content_type="image/svg+xml")


@staff_api("GET")
def resolve_label(request, *, token):
    label = PlantLabel.objects.select_related("run__card").filter(token=token).first()
    if not label:
        return JsonResponse({"error": "Этикетка не найдена в этом реестре."}, status=404)
    return JsonResponse({"serial": label.serial, "card": label.run.card.token})


def _validate(uid, items):
    if not isinstance(items, list) or not 1 <= len(items) <= 50:
        raise ValidationError("Выберите от 1 до 50 образцов.")
    try:
        uid = UUID(str(uid))
    except ValueError as exc:
        raise ValidationError("Не удалось распознать идентификатор запроса.") from exc
    if uid.version != 4:
        raise ValidationError("Нужен новый идентификатор запроса.")

    specs = {}
    for item in items:
        if not isinstance(item, dict) or set(item) != {"token", "count", "revision"}:
            raise ValidationError("Проверьте состав задания.")
        count, revision = item["count"], item["revision"]
        if type(count) is not int or not 1 <= count <= 50 or type(revision) is not int or revision < 1:
            raise ValidationError("Проверьте версию паспорта и количество этикеток от 1 до 50.")
        try:
            token = UUID(str(item["token"]))
        except ValueError as exc:
            raise ValidationError("Проверьте идентификатор паспорта.") from exc
        if token in specs:
            raise ValidationError("Укажите общее количество для каждого образца в одной строке.")
        specs[token] = (count, revision)
    if sum(count for count, _ in specs.values()) > 50:
        raise ValidationError("В одном задании может быть до 50 этикеток.")
    return uid, specs


def _replay(uid, expected):
    previous = list(PlantLabelRun.objects.filter(uid=uid).order_by("position").values_list(
        "actor_id", "card_id", "count", "revision",
    ))
    if not previous:
        return None
    if previous != expected:
        raise Conflict("Этот запрос уже использован для другой серии этикеток.")
    return list(PlantLabel.objects.filter(run__uid=uid).select_related("run__card").order_by("run__position", "pk"))


@transaction.atomic
def _allocate(actor, uid, specs):
    # Пересекающиеся задания блокируют паспорта в одном порядке, печатают в порядке выбора.
    cards = {c.token: c for c in PlantCard.objects.select_for_update().filter(
        token__in=specs.keys(),
    ).only("token", "revision", "code").order_by("pk")}
    if len(cards) != len(specs):
        raise PlantCard.DoesNotExist
    expected = [(actor.pk, cards[t].pk, n, rev) for t, (n, rev) in specs.items()]
    previous = _replay(uid, expected)
    if previous is not None:
        return previous, False
    runs = []
    for position, (token, (count, revision)) in enumerate(specs.items()):
        card = cards[token]
        if card.revision != revision:
            raise Conflict(f"Паспорт {card.code} изменился. Обновите страницу и повторите выбор.")
        runs.append(PlantLabelRun(uid=uid, position=position, actor=actor, card=card, count=count, revision=revision))
    try:
        with transaction.atomic():
            PlantLabelRun.objects.bulk_create(runs)
    except IntegrityError:
        previous = _replay(uid, expected)
        if previous is None:
            raise
        return previous, False
    return PlantLabel.objects.bulk_create([PlantLabel(run=run) for run in runs for _ in range(run.count)]), True


def _issue(request, uid, items):
    try:
        labels, created = _allocate(request.user, *_validate(uid, items))
    except PlantCard.DoesNotExist:
        return JsonResponse({"error": "Паспорт не найден."}, status=404)
    except Conflict as exc:
        return JsonResponse({"error": str(exc)}, status=409)
    # Построение QR происходит после освобождения блокировок карточек.
    return JsonResponse({"labels": [{
        "serial": label.serial, "token": label.token, "card": label.run.card.token,
        "modules": _matrix(request, f"/labels/{label.token}"),
    } for label in labels]}, status=201 if created else 200)


@staff_api("POST")
def batch_labels(request, body):
    if set(body) != {"uid", "items"}:
        raise ValidationError("Проверьте состав задания.")
    return _issue(request, body["uid"], body["items"])


@staff_api("GET", "POST")
def card_labels(request, body=None, *, token):
    if body is not None:
        if set(body) != {"uid", "count", "revision"}:
            raise ValidationError("Проверьте состав задания.")
        return _issue(request, body["uid"], [{"token": token, "count": body["count"], "revision": body["revision"]}])
    card = PlantCard.objects.only("pk").filter(token=token).first()
    if not card:
        return JsonResponse({"error": "Паспорт не найден."}, status=404)

    rows = PlantLabel.objects.filter(run__card=card).select_related("run__actor").order_by("-pk")
    if "before" in request.GET:
        try:
            before = int(request.GET["before"])
            if not 0 < before < 2**63:
                raise ValueError
        except ValueError:
            return JsonResponse({"error": "Проверьте номер страницы."}, status=400)
        rows = rows.filter(pk__lt=before)
    items = list(rows[:21])
    result = {
        "rows": [{
            "serial": item.serial, "token": item.token, "actor": display(item.run.actor),
            "created_at": timezone.localtime(item.run.created_at),
        } for item in items[:20]],
        "next": items[19].pk if len(items) > 20 else None,
    }
    if request.GET.get("preview") == "1":
        result["preview"] = _matrix(request, f"/microplants/{token}")
    return JsonResponse(result)
