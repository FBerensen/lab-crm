"""Электронный паспорт связывает журналы по ключам, без копирования их содержимого."""
import re

from django.core.paginator import Paginator
from django.db.models import Count, Exists, OuterRef, Prefetch, Q, Subquery, Value
from django.db.models.functions import Concat
from django.http import JsonResponse
from django.utils import timezone

from api.access import staff_api
from lab.models import (
    NatCenterAliquot, NatCenterBatch as Batch, NatCenterStageEvent, Project, Sample, SampleCustody,
    SampleRecord, SourceBlock, SourceBlockWell, Task, lead,
)
from natcenter.tracking import _row
from .modules.batch import can_edit_samples


def page_data(qs, number, render, size=25):
    page = Paginator(qs, size).get_page(number)
    return {
        "rows": [render(item) for item in page],
        "total": page.paginator.count, "page": page.number, "pages": page.paginator.num_pages,
    }


def _pattern(term):
    # SQLite не выполняет регистронезависимый LIKE по кириллице.
    return "".join(
        "[" + c.lower() + c.upper() + "]" if "а" <= c.lower() <= "я" or c.lower() == "ё"
        else re.escape(c) for c in term
    )


def _identity(sample):
    return {"id": sample.pk, "code": sample.code, "kind": sample.kind}


def _catalog(batch):
    return {
        "id": batch.pk, "code": batch.display_code, "crop": batch.crop,
        "catalog_number": batch.accession.catalog_number if batch.accession_id else "",
        "variety": batch.accession.variety if batch.accession_id else "",
    }


def _sample_row(sample):
    material = sample.material_passport
    batch = next(iter(sample.linked), None)
    return {
        **_identity(sample),
        "projects": [p.title for p in sample.projects.all()],
        "vir": (material.vir_catalogue_number if material else "") or (
            batch.accession.catalog_number if batch and batch.accession_id else ""
        ),
        "species": material.species if material else "",
        "batch": _catalog(batch) if batch else None,
        "location": sample.storage_place.name if sample.storage_place_id else sample.location,
        "issued": sample.last_action == "issue", "confirmed": sample.confirmed,
    }


def _registry(params, pattern):
    qs = Sample.objects.all()
    if pattern:
        qs = qs.alias(label=Concat("series", Value(" №"), "number")).filter(
            Q(label__iregex=pattern) | Q(material_passport__species__iregex=pattern)
            | Q(projects__title__iregex=pattern) | Q(natcenter_records__intake_code__iregex=pattern)
            | Q(natcenter_records__accession__variety__iregex=pattern)
            | Q(natcenter_records__crop__iregex=pattern)
        ).distinct()
    vir = params.get("vir", "").strip()
    if vir:
        qs = qs.filter(Q(material_passport__vir_catalogue_number=vir)
                       | Q(natcenter_records__accession__catalog_number=vir)).distinct()
    if params.get("parent"):
        parent = params["parent"]
        if not parent.isascii() or not parent.isdigit() or len(parent) > 18:
            return JsonResponse({"error": "Проверьте код исходной пробы."}, status=400)
        qs = qs.filter(parent_id=int(parent))
    current = SampleRecord.objects.filter(sample_id=OuterRef("pk"), state="current")
    moves = SampleCustody.objects.filter(sample_id=OuterRef("pk")).order_by("-revision")
    qs = qs.annotate(confirmed=Exists(current), last_action=Subquery(moves.values("action")[:1]))
    scope = params.get("scope")
    if scope == "issued":
        qs = qs.filter(last_action="issue")
    elif scope == "confirmed":
        qs = qs.filter(confirmed=True)
    elif scope == "linked":
        qs = qs.filter(Exists(Batch.objects.filter(sample_id=OuterRef("pk"))))
    qs = qs.select_related("material_passport", "storage_place").prefetch_related(
        Prefetch("projects", queryset=Project.objects.only("title").order_by("title", "pk")),
        Prefetch("natcenter_records", to_attr="linked", queryset=Batch.objects.select_related("accession")
                 .only("sample_id", "intake_code", "crop", "accession__catalog_number", "accession__variety")
                 .order_by("sample_id", "-pk")[:1]),
    ).order_by("series", "number", "pk")
    return page_data(qs, params.get("page"), _sample_row)


@staff_api("GET")
def registry(request):
    params = request.GET
    section = params.get("section", "samples")
    pattern = _pattern(params.get("q", "").strip()[:120])
    if section == "inbox":
        qs = Batch.objects.filter(sample_id=None).select_related("accession", "registered_by")
        if pattern:
            qs = qs.filter(Q(intake_code__iregex=pattern) | Q(crop__iregex=pattern)
                           | Q(accession__variety__iregex=pattern))
        if params.get("vir", "").strip():
            qs = qs.filter(accession__catalog_number=params["vir"].strip())
        data = page_data(qs.order_by("-pk"), params.get("page"), lambda b: {
            **_catalog(b), "registered_by": b.registered_by.username if b.registered_by_id else "",
            "date": timezone.localdate(b.created_at),
        })
    elif section == "blocks":
        qs = SourceBlock.objects.select_related("created_by", "storage_place").annotate(filled=Count("wells"))
        if pattern:
            qs = qs.filter(Q(name__iregex=pattern) | Q(storage_place__name__iregex=pattern))
        data = page_data(qs.order_by("-pk"), params.get("page"), lambda b: {
            "id": b.pk, "code": b.code, "name": b.name, "date": timezone.localdate(b.created_at),
            "author": b.created_by.username, "location": b.storage_place.name if b.storage_place_id else "",
            "dna": b.default_dna_ul, "water": b.default_water_ul, "filled": b.filled,
        })
    elif section == "samples":
        data = _registry(params, pattern)
        if isinstance(data, JsonResponse):
            return data
    else:
        return JsonResponse({"error": "Неизвестный раздел реестра."}, status=400)
    return JsonResponse({**data, "can_create": can_edit_samples(request.user)})


def _batches():
    return Batch.objects.select_related("accession", "sample", "registered_by", "verified_by", "extracted_by").prefetch_related(
        Prefetch("events", to_attr="current_events", queryset=NatCenterStageEvent.objects.filter(current=True)
                 .select_related("actor").prefetch_related("teammates")),
    )


def _intake(batch, user):
    return {
        **_row(batch, user, False), "sample_id": batch.sample_id,
        "verified_by": batch.verified_by.username if batch.verified_by_id else "",
        "verified_at": timezone.localtime(batch.verified_at) if batch.verified_at else None,
        "qc": batch.get_qc_status_display(),
    }


@staff_api("GET")
def intake(request, batch_id):
    batch = _batches().filter(pk=batch_id).first()
    if not batch:
        return JsonResponse({"error": "Карточка Наццентра не найдена."}, status=404)
    return JsonResponse({"batch": _intake(batch, request.user), "can_link": lead(request.user)})


@staff_api("GET")
def detail(request, sample_id):
    sample = Sample.objects.select_related("material_passport", "parent", "storage_place").filter(pk=sample_id).first()
    if not sample:
        return JsonResponse({"error": "Паспорт не найден."}, status=404)
    material = sample.material_passport
    latest = sample.custody_events.select_related("recipient").first()
    result = sample.records.filter(state="current").select_related("reviewer").first()
    batches = [_intake(b, request.user) for b in _batches().filter(sample_id=sample.pk).order_by("-pk")]
    number = material.vir_catalogue_number if material else ""
    tasks = Task.objects.filter(Q(sample_id=sample.pk) | Q(samples=sample)).select_related(
        "owner", "project").distinct().order_by("-changed_at", "-pk")
    positions = SourceBlockWell.objects.filter(sample=sample).select_related("block").order_by("block_id", "row", "column")
    aliquots = NatCenterAliquot.objects.filter(batch__sample=sample).select_related("storage_place", "source_block")
    return JsonResponse({
        **_identity(sample), "can_edit": can_edit_samples(request.user), "note": sample.note,
        "type": sample.get_sample_type_display(), "plant_part": sample.plant_part,
        "sampling_location": sample.sampling_location, "sampling_date": sample.sampling_date,
        "received": sample.received_in_lab_date, "vir": number,
        "species": material.species if material else "", "origin": material.origin if material else "",
        "conflict": bool(number and any(b["catalog_number"] and number != b["catalog_number"] for b in batches)),
        "location": sample.storage_place.name if sample.storage_place_id else sample.location,
        "recipient": latest.recipient.username if latest and latest.action == "issue" else "",
        "projects": [{"id": p.pk, "title": p.title, "kind": p.kind, "manager": p.manager.username, "due": p.due}
                     for p in sample.projects.select_related("manager").order_by("title", "pk")],
        "parent": _identity(sample.parent) if sample.parent_id else None,
        "children": page_data(Sample.objects.filter(parent=sample).order_by("pk"),
                              request.GET.get("children"), _identity, 10),
        "batches": batches,
        "aliquots": page_data(aliquots, request.GET.get("aliquots"), lambda a: {
            "id": a.pk, "label": a.label, "position": a.well_position,
            "block": a.source_block.code if a.source_block_id else "",
            "location": a.storage_place.name if a.storage_place_id else "",
        }, 12),
        "tasks": page_data(tasks, request.GET.get("tasks"), lambda t: {
            "id": t.pk, "title": t.title, "project": t.project.title, "owner": t.owner.username,
            "status": t.status, "due": t.due, "parent": t.parent_id,
        }, 8),
        "positions": page_data(positions, request.GET.get("positions"),
                               lambda w: {"block": w.block.name, "code": w.block.code, "position": w.position}, 12),
        "result": {"text": result.text, "reviewer": result.reviewer.username,
                   "date": timezone.localdate(result.reviewed_at)} if result else None,
    })
