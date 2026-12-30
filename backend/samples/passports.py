"""Электронный паспорт связывает журналы по ключам, без копирования их содержимого."""
import re

from django.core.paginator import Paginator
from django.db.models import Count, Exists, F, OuterRef, Prefetch, Q, Subquery, Value
from django.db.models.functions import Coalesce, Concat, NullIf
from django.http import JsonResponse
from django.utils import timezone

from api.access import staff_api
from lab.models import (
    NatCenterAliquot, NatCenterBatch as Batch, NatCenterStageEvent, Project, Sample, SampleCustody,
    SampleRecord, SourceBlockWell, Task, lead,
)
from natcenter.tracking import _row
from .access import own_batches, restricted, visible_blocks, visible_samples
from .modules.batch import can_edit_samples
from .preparation import describe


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
    tasks = {t.pk: t for t in getattr(sample, "single_tasks", []) + getattr(sample, "group_tasks", [])}
    return {
        **_identity(sample),
        "crop": sample.crop,
        "tasks": [{"id": t.pk, "title": t.title, "owner": t.owner.username} for t in tasks.values()],
        "projects": [p.title for p in sample.projects.all()],
        "vir": (material.vir_catalogue_number if material else "") or (
            batch.accession.catalog_number if batch and batch.accession_id else ""
        ),
        "species": material.species if material else "",
        "batch": _catalog(batch) if batch else None,
        "location": sample.storage_place.name if sample.storage_place_id else sample.location,
        "issued": sample.last_action == "issue", "confirmed": sample.confirmed,
    }


def _options(qs, params, filters, key):
    # Ограничиваем объём ответа, оставляя доступными старые задачи и номера.
    page = Paginator(qs, 100).get_page(params.get(key + "_page"))
    filters[key] = list(page)
    if page.paginator.num_pages > 1:
        filters[key + "_pager"] = {"page": page.number, "pages": page.paginator.num_pages}


def _filtered_samples(qs, params, filters):
    latest = Batch.objects.filter(sample_id=OuterRef("pk")).order_by("-pk")
    qs = qs.annotate(crop=Coalesce(NullIf("material_passport__species", Value("")),
                                    Subquery(latest.values("crop")[:1]), Value("")))
    if filters is not None:
        filters["crops"] = list(qs.exclude(crop="").values("crop").annotate(total=Count("pk")).order_by("crop"))
    if params.get("crop"):
        qs = qs.filter(crop=params["crop"])
    owner, task = params.get("owner"), params.get("task")
    if filters is not None:
        tasks = Task.objects.filter(Q(sample__in=qs) | Q(samples__in=qs)).distinct()
        filters["owners"] = list(tasks.values("owner_id", username=F("owner__username")).order_by("username"))
        if owner:
            tasks = tasks.filter(owner_id=owner)
        _options(tasks.values("id", "title").order_by("-pk"), params, filters, "tasks")
    if owner or task:
        # Привязка одной задачи и исполнителя, включая оба формата связи.
        matches = Task.objects.all()
        if owner:
            matches = matches.filter(owner_id=owner)
        if task:
            matches = matches.filter(pk=task)
        qs = qs.filter(Q(pk__in=matches.values("sample_id")) | Q(pk__in=matches.values("samples")))
    if filters is not None:
        numbers = qs.annotate(vir=Coalesce(NullIf("material_passport__vir_catalogue_number", Value("")),
                                          Subquery(latest.values("accession__catalog_number")[:1]), Value("")))
        _options(numbers.exclude(vir="").values("vir").annotate(
            total=Count("pk", distinct=True)).order_by("vir"), params, filters, "numbers")
    vir = params.get("vir", "").strip()
    if vir:
        qs = qs.filter(Q(material_passport__vir_catalogue_number=vir)
                       | Q(natcenter_records__accession__catalog_number=vir)).distinct()
    return qs


def _registry(qs, params, pattern):
    if pattern:
        qs = qs.alias(label=Concat("series", Value(" №"), "number")).filter(
            Q(label__iregex=pattern) | Q(material_passport__species__iregex=pattern)
            | Q(projects__title__iregex=pattern) | Q(natcenter_records__intake_code__iregex=pattern)
            | Q(natcenter_records__accession__variety__iregex=pattern)
            | Q(natcenter_records__crop__iregex=pattern)
        ).distinct()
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
    ).order_by("crop", "series", "number", "pk")
    if params.get("filters") == "1":
        tasks = Task.objects.select_related("owner").only("sample_id", "title", "owner__username").order_by("-pk")
        if params.get("owner"):
            tasks = tasks.filter(owner_id=params["owner"])
        if params.get("task"):
            tasks = tasks.filter(pk=params["task"])
        qs = qs.prefetch_related(
            Prefetch("tasks", queryset=tasks[:3], to_attr="group_tasks"),
            Prefetch("task_set", queryset=tasks[:3], to_attr="single_tasks"),
        )
    return page_data(qs, params.get("page"), _sample_row)


@staff_api("GET")
def registry(request):
    params = request.GET
    section = params.get("section", "samples")
    pattern = _pattern(params.get("q", "").strip()[:120])
    groups = set(request.user.groups.values_list("name", flat=True))
    limited = restricted(request.user, groups)
    mine = limited or params.get("mine") == "1"
    filters = {} if params.get("filters") == "1" else None
    for key in ("owner", "task"):
        value = params.get(key)
        if value and not re.fullmatch(r"[1-9][0-9]{0,17}", value):
            return JsonResponse({"error": "Проверьте исполнителя и задачу."}, status=400)
    if section in ("samples", "blocks"):
        samples = visible_samples(request.user, mine=mine)
        if section == "blocks":
            samples = samples.filter(Exists(SourceBlockWell.objects.filter(sample_id=OuterRef("pk"))))
        samples = _filtered_samples(samples, params, filters)
    if section == "inbox":
        qs = own_batches(request.user) if mine else Batch.objects.all()
        qs = qs.filter(sample_id=None).select_related("accession", "registered_by")
        if filters is not None:
            filters["crops"] = list(qs.values("crop").annotate(total=Count("pk", distinct=True)).order_by("crop"))
        if params.get("crop"):
            qs = qs.filter(crop=params["crop"])
        if filters is not None:
            numbers = qs.exclude(accession=None).values(vir=F("accession__catalog_number"))
            _options(numbers.annotate(total=Count("pk", distinct=True)).order_by("vir"), params, filters, "numbers")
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
        qs = visible_blocks(request.user, mine=mine).select_related("created_by", "storage_place")
        qs = qs.annotate(filled=Count("wells"))
        if any(params.get(k) for k in ("owner", "task", "crop", "vir")):
            qs = qs.filter(pk__in=SourceBlockWell.objects.filter(sample__in=samples).values("block_id"))
        if pattern:
            qs = qs.filter(Q(name__iregex=pattern) | Q(storage_place__name__iregex=pattern))
        data = page_data(qs.order_by("-pk"), params.get("page"), lambda b: {
            "id": b.pk, "code": b.code, "name": b.name, "date": timezone.localdate(b.created_at),
            "author": b.created_by.username, "location": b.storage_place.name if b.storage_place_id else "",
            "dna": b.default_dna_ul, "water": b.default_water_ul, "filled": b.filled,
        })
    elif section == "samples":
        data = _registry(samples, params, pattern)
        if isinstance(data, JsonResponse):
            return data
    else:
        return JsonResponse({"error": "Неизвестный раздел реестра."}, status=400)
    return JsonResponse({**data, "can_create": can_edit_samples(request.user, groups),
                         "restricted": limited, "filters": filters})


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
        "extraction_method": batch.extraction_method if batch.extracted_on else "",
        "extracted_on": batch.extracted_on,
    }


@staff_api("GET")
def intake(request, batch_id):
    qs = _batches().filter(pk=batch_id)
    if restricted(request.user):
        qs = qs.filter(Q(sample__in=visible_samples(request.user, mine=True))
                       | Q(sample=None, pk__in=own_batches(request.user)))
    batch = qs.first()
    if not batch:
        return JsonResponse({"error": "Карточка Наццентра не найдена."}, status=404)
    return JsonResponse({"batch": _intake(batch, request.user), "can_link": lead(request.user)})


@staff_api("GET")
def detail(request, sample_id):
    available = visible_samples(request.user)
    sample = available.select_related("material_passport", "parent", "storage_place",
                                      "preparation__updated_by").filter(pk=sample_id).first()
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
        "preparation": describe(sample),
        "type": sample.get_sample_type_display(), "plant_part": sample.plant_part,
        "sampling_location": sample.sampling_location, "sampling_date": sample.sampling_date,
        "received": sample.received_in_lab_date, "vir": number,
        "species": material.species if material else "", "origin": material.origin if material else "",
        "conflict": bool(number and any(b["catalog_number"] and number != b["catalog_number"] for b in batches)),
        "location": sample.storage_place.name if sample.storage_place_id else sample.location,
        "recipient": latest.recipient.username if latest and latest.action == "issue" else "",
        "projects": [{"id": p.pk, "title": p.title, "kind": p.kind, "manager": p.manager.username, "due": p.due}
                     for p in sample.projects.select_related("manager").order_by("title", "pk")],
        "parent": _identity(sample.parent) if sample.parent_id and available.filter(pk=sample.parent_id).exists() else None,
        "children": page_data(available.filter(parent=sample).order_by("pk"),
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
