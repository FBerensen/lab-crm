"""Реестр неизменяемых копий документов. Содержимое файлов не исполняется."""
import logging
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from django import forms
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.http import FileResponse, JsonResponse
from django.urls import reverse
from django.utils import timezone

from api.access import staff_api
from lab.admin import audit
from lab.models import lead
from .models import MarkerDocument


logger = logging.getLogger(__name__)


class DocumentForm(forms.ModelForm):
    class Meta:
        model = MarkerDocument
        fields = ("crop", "marker", "kind", "version", "title", "paper_ref", "file")

    def clean_crop(self):
        value = " ".join(self.cleaned_data["crop"].split())
        return value.capitalize()

    def clean_marker(self):
        return " ".join(self.cleaned_data["marker"].upper().split())

    def clean_file(self):
        upload = self.cleaned_data["file"]
        if upload.size > 20 * 1024 * 1024:
            raise ValidationError("Размер документа не должен превышать 20 МБ.")
        extension = Path(upload.name).suffix.lower()
        try:
            if extension == ".pdf" and upload.read(5) == b"%PDF-":
                return upload
            if extension in (".xlsx", ".docx"):
                part = "xl/workbook.xml" if extension == ".xlsx" else "word/document.xml"
                with ZipFile(upload) as archive:
                    names = archive.namelist()
                    if (part in names and "[Content_Types].xml" in names
                            and not any(name.lower().endswith("vbaproject.bin") for name in names)):
                        return upload
        except BadZipFile:
            pass
        finally:
            upload.seek(0)
        raise ValidationError("Выберите документ XLSX, DOCX или PDF без макросов.")


def _visible(user):
    records = MarkerDocument.objects.select_related("author", "reviewer")
    if lead(user):
        return records
    return records.filter(Q(author=user) | Q(state=MarkerDocument.State.CURRENT))


def _store(request):
    form = DocumentForm(request.POST, request.FILES)
    if not form.is_valid():
        errors = " ".join(message for field in form.errors.values() for message in field)
        return JsonResponse({"error": errors}, status=400)
    doc = form.save(commit=False)
    doc.author = request.user
    doc.original_name = doc.file.name
    try:
        with transaction.atomic():
            doc.save()
            audit(request.user, doc, "Загружена новая версия документа")
    except Exception as exc:
        # Файловое хранилище не участвует в откате транзакции.
        if doc.file._committed:
            doc.file.delete(save=False)
        if isinstance(exc, IntegrityError):
            return JsonResponse({"error": "Такая версия уже зарегистрирована."}, status=409)
        if isinstance(exc, OSError):
            logger.exception("Ошибка хранилища документов")
            return JsonResponse({"error": "Не удалось записать файл."}, status=500)
        raise
    return JsonResponse({"id": doc.pk, "state": doc.state}, status=201)


def _choices(items):
    return [{"value": value, "label": label} for value, label in items]


def _values(qs, field):
    return list(qs.order_by(field).values_list(field, flat=True).distinct())


def _catalogue(request, qs):
    """Только действующие версии. Пустая культура обозначает старые документы."""
    qs = qs.filter(state=MarkerDocument.State.CURRENT, kind=request.GET.get("kind"))
    if "crop" not in request.GET:
        return JsonResponse({"crops": _values(qs, "crop")})
    qs = qs.filter(crop=request.GET["crop"])
    if "marker" not in request.GET:
        return JsonResponse({"markers": _values(qs, "marker")})
    doc = qs.filter(marker=request.GET["marker"]).values(
        "id", "crop", "marker", "version", "title", "paper_ref",
    ).first()
    if doc:
        doc["download"] = reverse("marker_download", args=[doc["id"]])
    return JsonResponse({"document": doc})


@staff_api("GET", "POST", multipart=True)
def documents(request):
    if request.method == "POST":
        return _store(request)
    qs = _visible(request.user)
    if request.GET.get("catalogue") == "1":
        return _catalogue(request, qs)
    crops = _values(qs, "crop")
    if "crop" in request.GET:
        qs = qs.filter(crop=request.GET["crop"])
    state = request.GET.get("state", MarkerDocument.State.CURRENT)
    if state:
        qs = qs.filter(state=state)
    kind = request.GET.get("kind")
    if kind:
        qs = qs.filter(kind=kind)
    marker = request.GET.get("marker", "").strip().upper()
    if marker:
        qs = qs.filter(marker__contains=marker)
    pages = Paginator(qs, 25)
    page = pages.get_page(request.GET.get("page", 1))
    return JsonResponse({
        "crops": crops,
        "can_review": lead(request.user),
        "kinds": _choices(MarkerDocument.Kind.choices),
        "states": _choices(MarkerDocument.State.choices),
        "total": pages.count, "page": page.number, "pages": pages.num_pages,
        "documents": [{
            "id": doc.pk, "crop": doc.crop, "marker": doc.marker, "kind": doc.get_kind_display(),
            "version": doc.version, "title": doc.title, "paper_ref": doc.paper_ref,
            "state": doc.state, "state_label": doc.get_state_display(),
            "filename": doc.original_name,
            "download": reverse("marker_download", args=[doc.pk]),
            "author": doc.author.get_username(), "created_at": doc.created_at,
            "reviewer": doc.reviewer.get_username() if doc.reviewer_id else None,
            "reviewed_at": doc.reviewed_at,
        } for doc in page],
    })


@staff_api("GET")
def download(request, pk):
    doc = _visible(request.user).filter(pk=pk).first()
    if doc is None:
        return JsonResponse({"error": "Документ недоступен."}, status=404)
    try:
        stream = doc.file.open("rb")
    except FileNotFoundError:
        return JsonResponse({"error": "Файл отсутствует в хранилище."}, status=404)
    return FileResponse(stream, as_attachment=True, filename=doc.original_name,
                        content_type="application/octet-stream")


@staff_api("POST")
@transaction.atomic
def review(request, body):
    if not lead(request.user):
        return JsonResponse({"error": "Требуется роль руководителя."}, status=403)
    pk = body.get("id")
    if type(pk) is not int or not 0 < pk < 2**63:
        raise ValidationError("Выберите документ.")
    target = MarkerDocument.objects.filter(pk=pk).first()
    if not target:
        return JsonResponse({"error": "Документ не найден."}, status=404)
    # Единый порядок блокировки при одновременной смене версий.
    group = MarkerDocument.objects.select_for_update().filter(
        crop=target.crop, marker=target.marker, kind=target.kind,
    ).order_by("pk")
    records = {item.pk: item for item in group}
    target = records[pk]
    state = MarkerDocument.State
    if body.get("action") == "approve" and target.state == state.DRAFT:
        for item in records.values():
            if item.state == state.CURRENT:
                item.state = state.ARCHIVED
                item.save(update_fields=["state"])
                audit(request.user, item, f"Заменена документом №{target.pk}")
        target.state = state.CURRENT
        target.reviewer = request.user
        target.reviewed_at = timezone.now()
        target.save(update_fields=["state", "reviewer", "reviewed_at"])
    elif body.get("action") == "archive" and target.state != state.ARCHIVED:
        target.state = state.ARCHIVED
        target.save(update_fields=["state"])
    else:
        return JsonResponse({"error": "Обновите список и проверьте статус документа."}, status=409)
    audit(request.user, target, target.get_state_display())
    return JsonResponse({"id": target.pk, "state": target.state})
