"""Регистрация версии документа и выдача авторских копий."""
from datetime import date
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ValidationError
from django.http import FileResponse, JsonResponse
from django.urls import reverse
from django.utils import timezone

from api.access import staff_api
from lab.models import lead
from registry.models import MarkerDocument
from .models import AssaySetup
from .services import export_assay_to_author_folder


def form_details(body):
    for key in ("title", "block_ref", "paper_ref", "program_notes", "axis_label"):
        if not isinstance(body.get(key, ""), str):
            raise ValidationError("Проверьте текстовые поля бланка.")
    day = body.get("actual_day")
    day = date.fromisoformat(day) if day is not None else timezone.localdate()
    doc_id = body.get("document_id")
    doc = None
    if doc_id is not None:
        if type(doc_id) is not int or not 0 < doc_id < 2**63:
            raise ValidationError("Выберите документ в справочнике.")
        doc = MarkerDocument.objects.select_for_update().filter(
            pk=doc_id, state=MarkerDocument.State.CURRENT, kind=body.get("assay_type", "pcr"),
        ).first()
        if doc is None:
            raise ValidationError("Версия недоступна для этого бланка. Обновите справочник.")
    return {"actual_day": day, "document": doc}


def save_restriction(user, body, details):
    if "expense" in body or "form_stock" in body:
        raise ValidationError("Регистрационный бланк рестрикции не списывает материалы.")
    count = body.get("samples_count")
    if type(count) is not int or not 1 <= count <= 2147483647:
        raise ValidationError("Укажите количество проб целым числом.")
    record = AssaySetup(
        **details, actor=user, assay_type=AssaySetup.AssayType.RESTRICTION,
        title=body.get("title", "").strip(), block_ref=body.get("block_ref", ""),
        paper_ref=body.get("paper_ref", ""), program_notes=body.get("program_notes", ""),
        samples_count=count, extra_rxn=0, polymerase_kind="restriction",
        reaction_volume_ul=0, dna_volume_ul=0, dna_conc_ng_ul=0, split_tubes=1,
    )
    record.full_clean()
    record.save()
    return saved_response(record)


def saved_response(record, result=None):
    return JsonResponse({
        "id": record.pk, "status": "saved", **(result or {}),
        "journal_file_path": export_assay_to_author_folder(record),
        "download": reverse("assay_copy", args=[record.pk]),
    }, status=201)


@staff_api("GET")
def download_copy(request, pk):
    records = AssaySetup.objects.all()
    if not lead(request.user):
        records = records.filter(actor=request.user)
    record = records.filter(pk=pk).first() if 0 < pk < 2**63 else None
    missing = JsonResponse({"error": "Копия недоступна."}, status=404)
    if not record or not record.journal_file_path:
        return missing
    root = Path(settings.MEDIA_ROOT).resolve()
    path = (root / record.journal_file_path).resolve()
    if not path.is_relative_to(root / "lab_journals") or path.suffix != ".xlsx":
        return missing
    try:
        stream = path.open("rb")
    except OSError:
        return missing
    return FileResponse(stream, as_attachment=True, filename=path.name)
