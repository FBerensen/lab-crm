"""Локальный журнал и закрытые вложения. В JSON нет путей к файлам."""
from hashlib import sha256
from io import BytesIO
from pathlib import Path

from django.core.files.base import ContentFile
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Exists, OuterRef, Prefetch, Q
from django.http import FileResponse, JsonResponse
from django.urls import reverse

from api.access import staff_api
from lab.models import SourceBlockWell, lead
from samples.access import restricted, visible_blocks, visible_samples
from samples.passports import _pattern
from worklog.modules.expenses import record
from .models import ElectrophoresisGel, ElectrophoresisLane, GelPhoto

MAX_BYTES = 8 * 1024 * 1024
MAX_PHOTOS = 8
MAX_ID = 2 ** 63 - 1


def _error(text, status=400):
    return JsonResponse({"error": text}, status=status)


def _number(text):
    if len(text) > 19 or not text.isdecimal():
        return None
    value = int(text)
    return value if value <= MAX_ID else None


def _gels(user):
    qs = ElectrophoresisGel.objects.all()
    if restricted(user):
        hidden = ElectrophoresisLane.objects.filter(
            gel_id=OuterRef("pk"), sample_id__isnull=False,
        ).exclude(sample_id__in=visible_samples(user, mine=True))
        qs = qs.filter(
            Q(actor=user) | Q(task__owner=user) | Q(task__reviewer=user) | Q(task__project__manager=user),
        ).exclude(Exists(hidden))
    return qs


def _photo(p):
    return {
        "id": p.pk, "url": reverse("gel_photo", args=[p.pk]), "size": p.size,
        "author": p.author.username, "created_at": p.created_at,
        "block_id": p.block_id, "block_revision": p.block_revision,
        "block": f"ИБ-{p.block_id:06d} · {p.block_name}" if p.block_id else "",
    }


def journal(request):
    qs = _gels(request.user)
    if request.GET.get("gel"):
        qs = qs.filter(pk=_number(request.GET["gel"].strip()) or 0)
    if request.GET.get("block"):
        block_id = _number(request.GET["block"].strip().upper().removeprefix("ИБ-"))
        qs = qs.filter(pk__in=GelPhoto.objects.filter(block_id=block_id or 0).values("gel_id"))
    qs = qs.select_related(
        "task", "laboratory_run__protocol", "buffer_lot__production_record__actor", "actor",
    ).prefetch_related(
        Prefetch("lanes", queryset=ElectrophoresisLane.objects.select_related("sample").order_by("lane_number")),
        Prefetch("photos", queryset=GelPhoto.objects.select_related("author")),
    ).order_by("-actual_day", "-pk")
    page = Paginator(qs, 12).get_page(request.GET.get("page"))
    manager = lead(request.user)
    gels = [
        {
            "id": g.pk,
            "actual_day": g.actual_day.isoformat(),
            "task": str(g.task),
            "laboratory_run": str(g.laboratory_run) if g.laboratory_run_id else "—",
            "buffer_lot": str(g.buffer_lot) if g.buffer_lot_id else "—",
            "agarose_percent": str(g.agarose_percent),
            "voltage_v": g.voltage_v,
            "duration_min": g.duration_min,
            "marker_name": g.marker_name or "—",
            "status": g.get_status_display(),
            "result_summary": g.result_summary,
            "actor": g.actor.username if g.actor_id else "—",
            "can_upload": manager or request.user.pk == g.actor_id,
            "photos": [_photo(p) for p in g.photos.all()],
            "lanes": [
                {
                    "lane_number": lane.lane_number,
                    "sample": lane.sample.code if lane.sample_id else "Контроль/Маркер",
                    "is_control": lane.is_control,
                    "sample_volume_ul": str(lane.sample_volume_ul),
                    "band_size_bp": lane.band_size_bp or "—",
                    "quality": lane.get_quality_display(),
                    "quality_code": lane.quality,
                    "note": lane.note,
                }
                for lane in g.lanes.all()
            ],
        }
        for g in page
    ]
    return JsonResponse({
        "gels": gels, "page": page.number, "pages": page.paginator.num_pages, "total": page.paginator.count,
        "limits": {"bytes": MAX_BYTES, "photos": MAX_PHOTOS},
    })


def _blocks(gel, user):
    samples = gel.lanes.filter(sample_id__isnull=False).values_list("sample_id", flat=True)
    if not samples.exists():
        samples = list(gel.task.samples.values_list("pk", flat=True))
        if gel.task.sample_id:
            samples.append(gel.task.sample_id)
    matches = SourceBlockWell.objects.filter(sample_id__in=samples).values("block_id")
    return visible_blocks(user).filter(pk__in=matches)


@staff_api("GET")
def blocks(request, gel_id):
    gel = _gels(request.user).filter(pk=gel_id).first() if gel_id <= MAX_ID else None
    if not gel:
        return _error("Запись не найдена.", 404)
    if request.user.pk != gel.actor_id and not lead(request.user):
        return _error("Прикрепить фото может исполнитель или руководитель.", 403)
    qs = _blocks(gel, request.user)
    term = request.GET.get("q", "").strip()[:100]
    if term:
        number = _number(term.upper().removeprefix("ИБ-"))
        qs = qs.filter(Q(name__iregex=_pattern(term)) | Q(pk=number or 0))
    rows = list(qs[:26])
    return JsonResponse({
        "rows": [{"id": b.pk, "label": str(b), "revision": b.revision} for b in rows[:25]],
        "more": len(rows) > 25,
    })


def _verified_type(file, raw):
    from PIL import Image

    # Декодируем только для проверки. Сохраняем исходные байты, без перекодирования.
    formats = {".png": "PNG", ".jpg": "JPEG", ".jpeg": "JPEG"}
    fmt = formats.get(Path(file.name).suffix.lower())
    if not fmt or file.content_type != "image/" + fmt.lower():
        return None
    if not raw.endswith(b"IEND\xaeB\x60\x82" if fmt == "PNG" else b"\xff\xd9"):
        return None
    try:
        with Image.open(BytesIO(raw), formats=[fmt]) as img:
            if max(img.size) > 8192 or img.width * img.height > 16_000_000 or getattr(img, "is_animated", False):
                return None
            img.verify()
        with Image.open(BytesIO(raw), formats=[fmt]) as img:
            img.load()
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        return None
    return file.content_type


@staff_api("POST", multipart=True)
def upload(request, gel_id):
    qs = _gels(request.user)
    gel = qs.filter(pk=gel_id).first() if gel_id <= MAX_ID else None
    if not gel:
        return _error("Запись не найдена.", 404)
    manager = lead(request.user)
    if request.user.pk != gel.actor_id and not manager:
        return _error("Прикрепить фото может исполнитель или руководитель.", 403)
    if set(request.FILES) != {"file"} or len(request.FILES.getlist("file")) != 1:
        return _error("Выберите один файл.")
    file = request.FILES["file"]
    if file.size > MAX_BYTES:
        return _error("Один файл может занимать до 8 МБ.", 413)
    block_id = revision = None
    if "block_id" in request.POST or "block_revision" in request.POST:
        block_id = _number(request.POST.get("block_id", ""))
        revision = _number(request.POST.get("block_revision", ""))
        if not block_id or revision is None:
            return _error("Выберите исходный блок заново.")
    raw = file.read(MAX_BYTES + 1)
    mime = _verified_type(file, raw)
    if not mime:
        return _error("Нужен корректный JPEG или PNG до 16 Мп, не более 8192 пикселей по стороне.", 415)
    digest = sha256(raw).hexdigest()
    saved = None
    try:
        with transaction.atomic():
            gel = qs.select_for_update().filter(pk=gel_id).first()
            if not gel or (not manager and gel.actor_id != request.user.pk):
                return _error("Запись больше недоступна.", 403)
            existing = gel.photos.filter(digest=digest).first()
            if existing:
                if existing.block_id != block_id or existing.block_revision != revision:
                    return _error("Снимок уже связан с этой записью. Проверьте блок у вложения.", 409)
                return JsonResponse({"photo": _photo(existing), "created": False})
            if gel.photos.count() >= MAX_PHOTOS:
                return _error("К одной записи можно прикрепить до 8 снимков.", 409)
            block = None
            if block_id:
                block = _blocks(gel, request.user).select_for_update().filter(pk=block_id).first()
                if not block or block.revision != revision:
                    return _error("Состав блока изменился или нет общих проб. Обновите список.", 409)
            photo = GelPhoto(
                gel=gel, block=block, block_name=block.name if block else "", block_revision=revision,
                author=request.user, size=len(raw), content_type=mime, digest=digest,
            )
            photo.file.save("photo", ContentFile(raw), save=False)
            saved = photo.file
            photo.save()
            record(request.user, photo, {
                "действие": "Прикрепление фотографии геля", "гель": gel.pk,
                "блок": block_id, "версия": revision, "байт": len(raw),
            })
    except Exception as exc:
        # Файловое хранилище не участвует в откате транзакции.
        if saved:
            saved.delete(save=False)
        if isinstance(exc, IntegrityError):
            return _error("Запись изменилась. Обновите журнал.", 409)
        if isinstance(exc, OSError):
            return _error("Сервер не смог сохранить файл. Проверьте свободное место.", 503)
        raise
    return JsonResponse({"photo": _photo(photo), "created": True}, status=201)


@staff_api("GET")
def download(request, photo_id):
    photo = GelPhoto.objects.filter(pk=photo_id, gel__in=_gels(request.user)).first() if photo_id <= MAX_ID else None
    if not photo:
        return _error("Фото не найдено.", 404)
    try:
        stream = photo.file.open("rb")
    except FileNotFoundError:
        return _error("Файл отсутствует в хранилище.", 404)
    ext = "png" if photo.content_type == "image/png" else "jpg"
    response = FileResponse(
        stream, as_attachment=request.GET.get("download") == "1", content_type=photo.content_type,
        filename=f"gel-{photo.gel_id}-{photo.pk}.{ext}",
    )
    response["X-Content-Type-Options"] = "nosniff"
    response["Content-Security-Policy"] = "default-src 'none'; sandbox"
    return response
