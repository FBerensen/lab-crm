"""Заключения по образцу и их версии. Доступ к файлам такой же, как к тексту."""
import logging
from pathlib import Path

from django import forms
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q
from django.http import FileResponse, JsonResponse
from django.urls import path, reverse
from django.utils import timezone

from .access import sample_api
from lab.admin import audit
from lab.models import Sample, lead
from .record_models import SampleRecord


logger = logging.getLogger(__name__)
State = SampleRecord.State
SIGNATURES = {
    ".pdf": b"%PDF-", ".png": b"\x89PNG\r\n\x1a\n", ".jpg": b"\xff\xd8\xff", ".jpeg": b"\xff\xd8\xff",
}


class RecordForm(forms.ModelForm):
    class Meta:
        model = SampleRecord
        fields = ("text", "file")

    def clean_file(self):
        upload = self.cleaned_data.get("file")
        if not upload:
            return upload
        if upload.size > 20 * 1024 * 1024:
            raise ValidationError("Размер файла не должен превышать 20 МБ.")
        signature = SIGNATURES.get(Path(upload.name).suffix.lower())
        header = upload.read(8)
        upload.seek(0)
        if not signature or not header.startswith(signature):
            raise ValidationError("Прикрепите файл PDF, PNG или JPEG.")
        return upload


def _visible(sample_id, user, can_review):
    records = SampleRecord.objects.filter(sample_id=sample_id)
    if not can_review:
        records = records.filter(Q(author=user) | Q(state=State.CURRENT))
    return records


def _serialize(record):
    return {
        "id": record.pk, "state": record.state, "state_label": record.get_state_display(),
        "text": record.text, "author": record.author.username, "created_at": timezone.localtime(record.created_at),
        "reviewer": record.reviewer.username if record.reviewer_id else "",
        "reviewed_at": timezone.localtime(record.reviewed_at) if record.reviewed_at else None,
        "comment": record.comment,
        "filename": record.original_name,
        "download": reverse("sample_record_download", args=[record.sample_id, record.pk]) if record.file else "",
    }


def _store(request, sample_id):
    form = RecordForm(request.POST, request.FILES)
    if not form.is_valid():
        return JsonResponse({"error": " ".join(error for errors in form.errors.values() for error in errors)}, status=400)
    record = form.save(commit=False)
    record.sample_id = sample_id
    record.author = request.user
    record.original_name = record.file.name if record.file else ""
    try:
        with transaction.atomic():
            record.save()
            audit(request.user, record, "Заключение передано на рассмотрение")
    except Exception as exc:
        # Хранилище файлов не участвует в откате транзакции.
        if record.file and record.file._committed:
            record.file.delete(save=False)
        if isinstance(exc, OSError):
            logger.exception("Ошибка хранилища заключений")
            return JsonResponse({"error": "Не удалось сохранить заключение."}, status=500)
        raise
    return JsonResponse({"id": record.pk, "state": record.state}, status=201)


@sample_api("GET", "POST", multipart=True)
def records(request, sample_id):
    if not 0 < sample_id < 2**63 or not Sample.objects.filter(pk=sample_id).exists():
        return JsonResponse({"error": "Образец не найден."}, status=404)
    if request.method == "POST":
        return _store(request, sample_id)
    can_review = lead(request.user)
    visible = _visible(sample_id, request.user, can_review).select_related("author", "reviewer")
    current = visible.filter(state=State.CURRENT).first()
    pages = Paginator(visible.exclude(state=State.CURRENT), 8)
    page = pages.get_page(request.GET.get("page"))
    return JsonResponse({
        "can_review": can_review, "current": _serialize(current) if current else None,
        "rows": [_serialize(record) for record in page],
        "total": pages.count, "page": page.number, "pages": pages.num_pages,
    })


@sample_api("POST")
@transaction.atomic
def review(request, body, sample_id):
    if not lead(request.user):
        return JsonResponse({"error": "Требуется роль руководителя."}, status=403)
    pk, action = body.get("id"), body.get("action")
    if type(pk) is not int or not 0 < pk < 2**63 or action not in ("approve", "return"):
        raise ValidationError("Выберите заключение и действие.")
    comment = body.get("comment", "")
    if not isinstance(comment, str) or len(comment) > 500 or (action == "return" and not comment.strip()):
        raise ValidationError("Укажите причину возврата до 500 символов.")
    # Общая блокировка даже при одновременном утверждении двух первых версий.
    if not 0 < sample_id < 2**63 or not Sample.objects.select_for_update().filter(pk=sample_id).exists():
        return JsonResponse({"error": "Образец не найден."}, status=404)
    records = SampleRecord.objects.filter(sample_id=sample_id)
    target = records.filter(pk=pk).first()
    if not target:
        return JsonResponse({"error": "Заключение не найдено."}, status=404)
    if target.state != State.PENDING:
        return JsonResponse({"error": "Это заключение уже рассмотрено. Обновите список."}, status=409)
    if action == "approve":
        current = records.filter(state=State.CURRENT).first()
        if current and (type(body.get("current")) is not int or body["current"] != current.pk):
            return JsonResponse({"error": "Утверждённое заключение изменилось. Обновите список."}, status=409)
        if current:
            current.state = State.ARCHIVED
            current.save(update_fields=["state"])
            audit(request.user, current, f"Заменено заключением №{target.pk}")
    target.state = State.CURRENT if action == "approve" else State.RETURNED
    target.reviewer = request.user
    target.reviewed_at = timezone.now()
    target.comment = comment.strip()
    target.save(update_fields=["state", "reviewer", "reviewed_at", "comment"])
    audit(request.user, target, target.get_state_display())
    return JsonResponse({"id": target.pk, "state": target.state})


@sample_api("GET")
def download(request, sample_id, pk):
    if not 0 < sample_id < 2**63 or not 0 < pk < 2**63:
        return JsonResponse({"error": "Вложение недоступно."}, status=404)
    record = _visible(sample_id, request.user, lead(request.user)).filter(pk=pk).first()
    if not record or not record.file:
        return JsonResponse({"error": "Вложение недоступно."}, status=404)
    try:
        stream = record.file.open("rb")
    except FileNotFoundError:
        return JsonResponse({"error": "Файл отсутствует в хранилище."}, status=404)
    return FileResponse(stream, as_attachment=True, filename=record.original_name, content_type="application/octet-stream")


urlpatterns = [
    path("", records, name="sample_records"),
    path("review/", review, name="sample_record_review"),
    path("<int:pk>/file/", download, name="sample_record_download"),
]
