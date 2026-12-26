"""Приём списка и точная сверка по каталожному номеру в пределах культуры."""
import json
from collections import Counter
from unicodedata import normalize

from django.core.exceptions import ValidationError
from django.core.signing import Signer
from django.db import IntegrityError, transaction
from django.db.models import F
from django.http import JsonResponse
from django.utils import timezone
from django.utils.crypto import constant_time_compare

from api.access import staff_api
from lab.models import Sample, lead
from .models import NatCenterAccession as Accession, NatCenterBatch as Batch


def _text(value, label, limit, required=True):
    if not isinstance(value, str) or "\0" in value:
        raise ValidationError(f"Проверьте поле «{label}».")
    value = value.strip()
    if required and not value:
        raise ValidationError(f"Заполните поле «{label}».")
    if len(value) > limit:
        raise ValidationError(f"Поле «{label}» — до {limit} символов.")
    return value


def _key(text):
    return " ".join(normalize("NFC", text).casefold().split())


def _identity(row):
    # Номер всегда сравниваем как строку. Регистр, префиксы и ведущие нули значимы.
    return _key(row["crop"]), row["catalog_number"]


def _passport_conflict(material, crop, number):
    if not material:
        return False
    return bool((material.vir_catalogue_number and material.vir_catalogue_number != number)
                or (material.species and _key(material.species) != _key(crop)))


def _catalog_lookup(crop, number):
    crop = _text(crop, "Культура", 120)
    number = _text(number, "№ кат. ВИР", 80)
    accession = Accession.objects.filter(crop_key=_key(crop), catalog_number=number).first()
    if not accession:
        raise ValidationError("Такого номера для этой культуры нет в справочнике. Проверьте номер и культуру.")
    return accession


@staff_api("POST", natcenter=True)
def lookup(request, body):
    entry = _catalog_lookup(body.get("crop", ""), body.get("catalog_number", ""))
    return JsonResponse({"catalog_number": entry.catalog_number, "crop": entry.crop, "variety": entry.variety})


@staff_api("POST", natcenter=True)
@transaction.atomic
def verify(request, body):
    """Руководитель может однократно привязать старую запись после сверки."""
    if not lead(request.user):
        return JsonResponse({"error": "Для сверки старых записей нужен руководитель."}, status=403)
    pk, revision = body.get("id"), body.get("revision")
    if type(pk) is not int or type(revision) is not int or not (0 < pk < 2**63 and 0 <= revision < 2**31):
        raise ValidationError("Выберите образец.")
    batch = Batch.objects.filter(pk=pk, revision=revision, accession__isnull=True)
    item = batch.select_related("sample__material_passport").first()
    if item is not None:
        entry = _catalog_lookup(item.crop, body.get("catalog_number", ""))
        if item.sample_id and _passport_conflict(item.sample.material_passport, entry.crop, entry.catalog_number):
            raise ValidationError("Проверьте культуру и № ВИР в паспорте пробы.")
        if body.get("variety") != entry.variety:
            raise ValidationError("Проверьте название сорта по справочнику.")
        if batch.update(accession=entry, verified_by=request.user, verified_at=timezone.now(), revision=F("revision") + 1):
            return JsonResponse({"verified": True})
    return JsonResponse({"error": "Обновите список. Образец уже изменён или недоступен."}, status=409)


def _codes(keys):
    existing = set(Batch.objects.filter(intake_key__in=keys).values_list("intake_key", flat=True))
    numbers = {code.rsplit(" №", 1)[1] for code in keys if " №" in code}
    matching = {}
    materials = {}
    if numbers:
        for sample in Sample.objects.filter(number__in=numbers).select_related("material_passport").only(
            "series", "number", "material_passport__species", "material_passport__vir_catalogue_number",
        ):
            key = _key(sample.code)
            if key in keys:
                matching[key] = sample.pk if key not in matching else None
                materials[key] = sample.material_passport
        registered = set(Batch.objects.filter(sample_id__in=matching.values()).values_list("sample_id", flat=True))
        existing.update(k for k, pk in matching.items() if pk in registered)
    return existing, matching, materials


def _prepare(rows, catalog):
    prepared = []
    for source in rows:
        row = dict(source)
        row.setdefault("error", "")
        prepared.append(row)
        if row["error"]:
            continue
        try:
            row.update(
                code=_text(row.get("code", ""), "Код образца", 120, required=not catalog),
                crop=_text(row.get("crop", ""), "Культура", 120),
                catalog_number=_text(row.get("catalog_number", ""), "№ кат. ВИР", 80),
                variety=_text(row.get("variety", ""), "Сорт", 200, required=catalog),
                notes=_text(row.get("notes", ""), "Примечание", 1000, required=False),
            )
        except ValidationError as exc:
            row["error"] = exc.messages[0]

    candidates = [r for r in prepared if not r["error"]]
    codes = Counter(_key(r["code"]) for r in candidates)
    existing, matching, materials = (set(), {}, {}) if catalog else _codes(codes.keys())
    identities = Counter(_identity(r) for r in candidates)
    numbers = {n for _, n in identities}
    known = {(a.crop_key, a.catalog_number): a for a in Accession.objects.filter(catalog_number__in=numbers)}
    for row in candidates:
        key = _key(row["code"])
        identity = _identity(row)
        reference = known.get(identity)
        if catalog:
            if identities[identity] > 1:
                row["error"] = "Номер для этой культуры повторяется в справочнике."
            elif reference:
                row["error"] = ("Уже есть в справочнике." if reference.variety == row["variety"]
                                else f"Другой сорт в справочнике — {reference.variety}.")
        elif codes[key] > 1:
            row["error"] = "Код повторяется в файле."
        elif key in existing:
            row["error"] = "Образец с таким кодом уже есть в Наццентре."
        elif key in matching and matching[key] is None:
            row["error"] = "Найдено несколько проб с таким кодом. Уточните код."
        elif not reference:
            row["error"] = "Номер для этой культуры не найден в справочнике."
        elif _passport_conflict(materials.get(key), reference.crop, reference.catalog_number):
            row["error"] = "Культура или № ВИР не совпадают с паспортом пробы."
        elif row["variety"] and row["variety"] != reference.variety:
            row["error"] = f"Сорт не совпадает. В справочнике — {reference.variety}."
        else:
            row["variety"] = reference.variety
            row["crop"] = reference.crop
    return prepared, matching, known


def _save(user, prepared, matching, known, catalog):
    rows = [r for r in prepared if not r["error"]]
    if not rows:
        return JsonResponse({"error": "Нет проверенных строк для сохранения."}, status=400)
    try:
        with transaction.atomic():
            if catalog:
                Accession.objects.bulk_create([
                    Accession(crop=r["crop"], crop_key=_key(r["crop"]), catalog_number=r["catalog_number"],
                              variety=r["variety"], created_by=user) for r in rows
                ], batch_size=100)
            else:
                now = timezone.now()
                Batch.objects.bulk_create([
                    Batch(intake_code=r["code"], intake_key=_key(r["code"]), crop=r["crop"],
                          sample_id=matching.get(_key(r["code"])), notes=r["notes"], registered_by=user,
                          accession=known[_identity(r)], verified_by=user, verified_at=now,
                          extracted_on=None, extracted_by=None, extraction_method="") for r in rows
                ], batch_size=100)
    except IntegrityError:
        return JsonResponse({"error": "Список уже изменился. Повторите проверку."}, status=409)
    return JsonResponse({"created": len(rows), "skipped": len(prepared) - len(rows)}, status=201)


def register(user, body):
    fields = ("code", "crop", "catalog_number", "variety", "notes")
    prepared, matches, known = _prepare([{"row": 1, **{k: body.get(k, "") for k in fields}}], False)
    if prepared[0]["error"]:
        raise ValidationError(prepared[0]["error"])
    return _save(user, prepared, matches, known, False)


@staff_api("POST", multipart=True, natcenter=True)
def upload(request):
    from .imports import parse_upload, SheetRequired

    action, kind = request.POST.get("action"), request.POST.get("kind", "samples")
    if action not in ("preview", "commit") or kind not in ("catalog", "samples") or "file" not in request.FILES:
        return JsonResponse({"error": "Выберите файл и действие."}, status=400)
    catalog = kind == "catalog"
    if catalog and not lead(request.user):
        return JsonResponse({"error": "Справочник может загружать только руководитель."}, status=403)
    sheet = request.POST.get("sheet", "")
    try:
        rows = parse_upload(request.FILES["file"], sheet=sheet, crop=request.POST.get("crop", ""), catalog=catalog)
    except SheetRequired as exc:
        if action == "preview":
            return JsonResponse({"sheets": exc.sheets})
        return JsonResponse({"error": "Выберите лист и проверьте его."}, status=400)
    except ValidationError as exc:
        return JsonResponse({"error": " ".join(exc.messages)}, status=400)
    prepared, matching, known = _prepare(rows, catalog)
    invalid = sum(bool(r["error"]) for r in prepared)
    # Подтверждение относится к конкретному списку и результату сверки этого сотрудника.
    token = Signer(salt="natcenter.import").signature(json.dumps(
        [request.user.pk, kind, sheet, prepared, matching], ensure_ascii=False, sort_keys=True,
    ))
    if action == "preview":
        return JsonResponse({"rows": prepared, "total": len(rows), "valid": len(rows) - invalid,
                             "invalid": invalid, "token": token})
    if not constant_time_compare(token, request.POST.get("token", "")):
        return JsonResponse({"error": "Список изменился. Проверьте его ещё раз."}, status=409)
    if invalid and request.POST.get("skip_invalid") != "1":
        return JsonResponse({"error": "Исправьте ошибки или подтвердите пропуск этих строк."}, status=400)
    return _save(request.user, prepared, matching, known, catalog)
