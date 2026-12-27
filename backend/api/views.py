import logging
import re
from datetime import datetime
from decimal import Decimal

from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import connection, transaction
from django.db.models import Count, F, Prefetch, Q, Value
from django.db.models.functions import Concat, Round
from django.http import JsonResponse
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET

from .access import staff_api
from lab.models import (
    Project, Task, Sample, Lot, StoragePlace,
    PreparationProtocol, Preparation, Autoclaving,
    LaboratoryProtocol, LaboratoryProtocolRun, SourceBlock,
    WorkLog, ElectrophoresisGel, ElectrophoresisLane,
)
from assays.models import AssaySetup, AssayComponent
from assays.services import (
    VNIIR_PROTOCOL_PRESETS,
    build_default_vniir_components,
    calculate_vniir_master_mix,
    calculate_annealing_pair,
    calculate_gradient_layout,
    export_assay_to_author_folder,
)
from equipment.models import Instrument, InstrumentBooking
from natcenter.models import NatCenterBatch, NatCenterAliquot, NatCenterStageEvent
from knowledge.models import KnowledgeArticle
from lab.worklog6_permissions import can_post
from worklog.consumables import ExpenseConflict, attach_expense, available_expenses, with_expenses
from worklog.form_stock import attach_form_stock, review, search_lots
from worklog.lot_search import lot_match


logger = logging.getLogger(__name__)


@require_GET
def healthz_view(request):
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1")
    return JsonResponse({"status": "ok", "framework": "Django 5.2 + Vue 3"})


@staff_api("GET")
def api_overview(request):
    total_lots = Lot.objects.count()
    low_stock_lots = Lot.objects.filter(quantity__lt=F("reserved") + F("minimum")).count()
    return JsonResponse({
        "project": "LabCRM — Молекулярная селекция и ДНК-паспортизация",
        "backend": "Django 5.2 (REST JSON API)",
        "frontend": "Vue 3 (Vite + Pinia + Vue Router)",
        "modules": [
            {
                "key": "warehouse",
                "title": "Склад и хранение",
                "folder": "backend/warehouse/ ↔ frontend/src/modules/warehouse/",
                "count": total_lots,
                "subtitle": f"Партий на складе (ниже минимума: {low_stock_lots})",
                "places_count": StoragePlace.objects.filter(active=True).count(),
            },
            {
                "key": "solutions",
                "title": "Приготовление растворов",
                "folder": "backend/solutions/ ↔ frontend/src/modules/solutions/",
                "count": Preparation.objects.count(),
                "subtitle": f"Протоколов СОП: {PreparationProtocol.objects.filter(active=True).count()}",
                "autoclaving_count": Autoclaving.objects.count(),
            },
            {
                "key": "dna_extraction",
                "title": "Выделение ДНК и ПЦР",
                "folder": "backend/dna_extraction/ ↔ frontend/src/modules/dna_extraction/",
                "count": LaboratoryProtocolRun.objects.count(),
                "subtitle": f"Активных методик: {LaboratoryProtocol.objects.filter(active=True).count()}",
            },
            {
                "key": "electrophoresis",
                "title": "Форезы (Электрофорез)",
                "folder": "backend/electrophoresis/ ↔ frontend/src/modules/electrophoresis/",
                "count": ElectrophoresisGel.objects.count(),
                "subtitle": f"Дорожек геля: {ElectrophoresisLane.objects.count()}",
            },
            {
                "key": "samples",
                "title": "Образцы, Паспорта ВИР и Блоки 96",
                "folder": "backend/samples/ ↔ frontend/src/modules/samples/",
                "count": Sample.objects.count(),
                "subtitle": f"Планшетов A1–H12: {SourceBlock.objects.count()}",
            },
            {
                "key": "worklog",
                "title": "Проекты, Задачи и Журнал работ",
                "folder": "backend/worklog/ ↔ frontend/src/modules/worklog/",
                "count": Task.objects.count(),
                "subtitle": f"Проектов: {Project.objects.count()} · Записей журнала: {WorkLog.objects.count()}",
            },
        ],
    })


@staff_api("GET")
def api_warehouse(request):
    stock = request.GET.get("view") == "stock"
    queryset = Lot.objects.select_related("category", "storage_place").order_by("name", "pk")
    if stock:
        states = {
            "low": Q(quantity__lt=Round(F("reserved") + F("minimum"), 4)),
            "expired": Q(expiry__lt=timezone.localdate()),
            "pending": Q(released=False),
        }
        state = request.GET.get("state", "all")
        query = request.GET.get("q", "")[:240].replace("\x00", "").strip()
        if state != "all" and state not in states:
            return JsonResponse({"error": "Выберите фильтр по складу."}, status=400)
        summary = Lot.objects.aggregate(
            total=Count("pk"), **{key: Count("pk", filter=condition) for key, condition in states.items()},
        )
        if state in states:
            queryset = queryset.filter(states[state])
        if query:
            queryset = queryset.filter(lot_match(query))
        paginator = Paginator(queryset, 30)
        if not query:
            paginator.count = summary["total" if state == "all" else state]
        page = paginator.get_page(request.GET.get("page", 1))
        queryset = page.object_list
    else:
        queryset = queryset[:100]
    lots = [
        {
            "id": l.pk,
            "code": l.code,
            "name": l.name,
            "category": l.category.name if l.category_id else "—",
            "unit": l.unit,
            "quantity": str(l.quantity),
            "reserved": str(l.reserved),
            "free": str(l.free),
            "minimum": str(l.minimum),
            "storage_place": l.storage_place.name if l.storage_place_id else l.location,
            "expiry": l.expiry.isoformat() if l.expiry else "бессрочно",
            "released": l.released,
            "expired": l.expired,
            "low_stock": l.free < l.minimum,
        }
        for l in queryset
    ]
    if stock:
        return JsonResponse({"lots": lots, "summary": summary, "total": paginator.count,
                             "page": page.number, "pages": paginator.num_pages})
    places = [
        {
            "id": p.pk,
            "name": p.name,
            "parent": p.parent.name if p.parent_id else None,
            "active": p.active,
        }
        for p in StoragePlace.objects.select_related("parent").order_by("sort_order", "name")
    ]
    return JsonResponse({"lots": lots, "places": places})


@staff_api("GET")
def api_solutions(request):
    protocols = [
        {
            "id": p.pk,
            "title": p.title,
            "version": p.version,
            "product": str(p.product),
            "base_volume_ml": str(p.base_volume_ml),
            "target_ph": p.target_ph or "—",
            "requires_autoclaving": p.product.requires_autoclaving,
            "active": p.active,
        }
        for p in PreparationProtocol.objects.select_related("product").order_by("product__name", "title")
    ]
    preparations = [
        {
            "id": prep.pk,
            "actual_day": prep.actual_day.isoformat(),
            "protocol": prep.protocol,
            "planned_volume_ml": str(prep.planned_volume_ml) if prep.planned_volume_ml else None,
            "actual_volume_ml": str(prep.actual_volume_ml) if prep.actual_volume_ml else None,
            "qty": str(prep.qty),
            "processed": prep.processed,
            "autoclaving_required": prep.autoclaving_required,
            "autoclaving_done": prep.autoclaving_done,
            "approved": prep.approved_at is not None,
            "actor": prep.actor.username if prep.actor_id else "—",
            "output_code": prep.output.code if prep.output_id else None,
        }
        for prep in Preparation.objects.select_related("actor", "output").order_by("-actual_day", "-pk")[:100]
    ]
    return JsonResponse({"protocols": protocols, "preparations": preparations})


@staff_api("GET")
def api_dna_extraction(request):
    protocols = [
        {
            "id": p.pk,
            "code": p.code,
            "title": p.title,
            "version": p.version,
            "method_kind": p.get_method_kind_display(),
            "active": p.active,
        }
        for p in LaboratoryProtocol.objects.order_by("title", "version")
    ]
    runs = [
        {
            "id": r.pk,
            "task": str(r.task),
            "protocol": str(r.protocol),
            "executor": r.executor.username if r.executor_id else "—",
            "status": r.get_status_display(),
            "status_code": r.status,
            "started_on": r.started_on.isoformat() if r.started_on else "—",
            "finished_on": r.finished_on.isoformat() if r.finished_on else "—",
            "samples_count": r.sample_count,
            "result": r.result,
        }
        for r in LaboratoryProtocolRun.objects.select_related("task", "protocol", "executor")
        .annotate(sample_count=Count("samples")).order_by("-created_at", "-pk")[:100]
    ]
    return JsonResponse({"protocols": protocols, "runs": runs})


@staff_api("GET")
def api_electrophoresis(request):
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
        for g in ElectrophoresisGel.objects.select_related(
            "task", "laboratory_run__protocol", "buffer_lot__production_record__actor", "actor",
        ).prefetch_related(Prefetch(
            "lanes", queryset=ElectrophoresisLane.objects.select_related("sample").order_by("lane_number"),
        )).order_by("-actual_day", "-pk")[:50]
    ]
    return JsonResponse({"gels": gels})


@staff_api("GET")
def api_samples(request):
    samples = [
        {
            "id": s.pk,
            "code": s.code,
            "series": s.series,
            "number": s.number,
            "kind": s.kind,
            "sample_type": s.get_sample_type_display() if s.sample_type else "—",
            "storage_place": s.storage_place.name if s.storage_place_id else (s.location or "—"),
            "vir_number": s.material_passport.vir_catalogue_number if s.material_passport_id else "—",
            "species": s.material_passport.species if s.material_passport_id else "—",
        }
        for s in Sample.objects.select_related("storage_place", "material_passport").order_by("series", "number")[:100]
    ]
    blocks = [
        {
            "id": b.pk,
            "name": b.name,
            "created_on": timezone.localdate(b.created_at).isoformat(),
            "actor": b.created_by.username,
            "storage_place": b.storage_place.name if b.storage_place_id else "—",
            "dna_volume_ul": str(b.default_dna_ul),
            "water_volume_ul": str(b.default_water_ul),
            "wells_count": b.well_count,
        }
        for b in SourceBlock.objects.select_related("created_by", "storage_place")
        .annotate(well_count=Count("wells")).order_by("-created_at", "-pk")[:50]
    ]
    return JsonResponse({"samples": samples, "blocks": blocks})


@staff_api("GET")
def api_worklog(request):
    tasks = [
        {
            "id": t.pk,
            "title": t.title,
            "project": t.project.title,
            "owner": t.owner.username,
            "reviewer": t.reviewer.username,
            "stage": t.stage,
            "status": t.status,
            "due": t.due.isoformat(),
        }
        for t in Task.objects.select_related("project", "owner", "reviewer").order_by("-pk")[:100]
    ]
    journals = list(WorkLog.objects.select_related("actor", "task").order_by("-actual_day", "-pk")[:100])
    visible = WorkLog.objects.filter(pk__in=[w.pk for w in journals])
    if not can_post(request.user):
        visible = visible.filter(actor=request.user)
    expenses = set(with_expenses(visible).values_list("pk", flat=True))
    logs = [
        {
            "id": w.pk,
            "actual_day": w.actual_day.isoformat(),
            "actor": w.actor.username,
            "task": str(w.task) if w.task_id else "—",
            "operation": w.operation,
            "detail": w.detail,
            "expenses": w.pk in expenses,
        }
        for w in journals
    ]
    return JsonResponse({
        "tasks": tasks, "worklogs": logs,
        "plans_url": reverse("admin:lab_taskmaterialplan_changelist"),
        "new_entry_url": reverse("admin:lab_worklog_add"),
    })


@staff_api("GET")
def api_assays_presets(request):
    presets = [
        {**p, "components": build_default_vniir_components(p)}
        for p in VNIIR_PROTOCOL_PRESETS
    ]
    cyclers = [
        {
            "id": i.pk,
            "name": i.name,
            "code": i.code,
            "gradient_axis": i.gradient_axis,
        }
        for i in Instrument.objects.filter(kind="thermocycler").order_by("pk")
    ]
    return JsonResponse({
        "presets": presets,
        "default_components": build_default_vniir_components(),
        "thermocyclers": cyclers,
    })


@staff_api("GET", "POST")
def form_stock(request, body=None):
    if body is None:
        return JsonResponse({"lots": search_lots(request.GET.get("q", "").strip()[:240])})
    return _save_assay(request.user, body, stock_preview=True)


@transaction.atomic
def _save_assay(user, body, *, stock_preview=False):
    blocks = body.get("blocks_json") or []
    blocks_sum = sum(int(b.get("rxn") or 0) for b in blocks)
    samples_count = blocks_sum if blocks_sum > 0 else int(body.get("samples_count", 96))
    extra_rxn = int(body.get("extra_rxn", 8))
    total_rxn = samples_count + int(body.get("controls_count", 0)) + extra_rxn
    v_rxn = float(body.get("reaction_volume_ul", 20))
    v_dna = float(body.get("dna_volume_ul", 4))
    split_tubes = max(int(body.get("split_tubes", 2)), 1)

    raw_components = body.get("components") or build_default_vniir_components()
    calc = calculate_vniir_master_mix(raw_components, total_rxn, v_rxn, v_dna, split_tubes)
    if not calc["balance_ok"]:
        return JsonResponse({"error": calc["balance_status"]}, status=400)

    if stock_preview:
        return JsonResponse(review(user, calc["rows"], body.get("links", {})))
    if "expense" in body and "form_stock" in body:
        raise ValidationError("Выберите только один источник расхода.")

    assay = AssaySetup(
        actor=user,
        assay_type=body.get("assay_type", "pcr"),
        title=body.get("title", "Постановка ПЦР"),
        protocol_preset=body.get("protocol_preset", ""),
        instrument_id=int(body["instrument_id"]) if body.get("instrument_id") else None,
        blocks_json=blocks,
        samples_count=samples_count,
        controls_count=int(body.get("controls_count", 0)),
        extra_rxn=extra_rxn,
        reaction_volume_ul=Decimal(str(v_rxn)),
        dna_volume_ul=Decimal(str(v_dna)),
        dna_conc_ng_ul=Decimal(str(body.get("dna_conc_ng_ul", 10))),
        split_tubes=split_tubes,
        forward_primer_seq=body.get("forward_primer_seq", ""),
        reverse_primer_seq=body.get("reverse_primer_seq", ""),
        primer_3_seq=body.get("primer_3_seq", ""),
        primer_4_seq=body.get("primer_4_seq", ""),
        polymerase_kind=body.get("polymerase_kind", "taq"),
        annealing_temp_c=Decimal(str(body["annealing_temp_c"])) if body.get("annealing_temp_c") else None,
        program_1=body.get("program_1", ""),
        program_2=body.get("program_2", ""),
        program_notes=body.get("program_notes", ""),
    )
    assay.full_clean()
    assay.save()
    for idx, row in enumerate(calc["rows"], 1):
        AssayComponent.objects.create(
            assay=assay,
            position=idx * 10,
            name=row["name"],
            reagent_hint=row["reagent_hint"],
            unit_mode=row["unit_mode"],
            stock_conc=Decimal(str(row["stock_conc"])),
            final_conc=Decimal(str(row["final_conc"])),
            volume_per_rxn_ul=Decimal(str(row["volume_per_rxn_ul"])),
        )
    result = {"id": assay.pk, "status": "saved"}
    if "form_stock" in body:
        result["expense"] = attach_form_stock(user, assay, calc["rows"], body["form_stock"])
    elif "expense" in body:
        result["expense"] = attach_expense(assay, user, body["expense"])
    result["journal_file_path"] = export_assay_to_author_folder(assay)
    return JsonResponse(result, status=201)


@staff_api("GET", "POST")
def api_assays(request, body=None):
    if request.method == "POST":
        try:
            return _save_assay(request.user, body)
        except ExpenseConflict as exc:
            return JsonResponse({"error": str(exc)}, status=409)
        except PermissionDenied:
            return JsonResponse({"error": "Выберите собственную запись журнала."}, status=403)
        except OSError:
            logger.exception("Не удалось сохранить файл журнала")
            return JsonResponse({"error": "Не удалось записать файл журнала."}, status=500)

    if request.GET.get("expenses") == "1":
        return JsonResponse({"expenses": available_expenses(request.user)})
    approver = can_post(request.user)
    items = [
        {
            "id": a.pk,
            "actual_day": a.actual_day.isoformat(),
            "assay_type": a.assay_type,
            "assay_type_label": a.get_assay_type_display(),
            "title": a.title,
            "protocol_preset": a.protocol_preset,
            "samples_count": a.samples_count,
            "extra_rxn": a.extra_rxn,
            "effective_reactions": str(a.total_reactions_with_extra),
            "split_tubes": a.split_tubes,
            "annealing_temp_c": str(a.annealing_temp_c) if a.annealing_temp_c else "—",
            "program_1": a.program_1 or "—",
            "instrument": str(a.instrument) if a.instrument_id else "—",
            "actor": a.actor.username if a.actor_id else "—",
            "journal_file_path": a.journal_file_path,
            "expense": ({"worklog": a.work_expense.worklog_id, "status": a.work_expense.status}
                        if hasattr(a, "work_expense") and (a.actor_id == request.user.pk or approver) else None),
        }
        for a in AssaySetup.objects.select_related("actor", "instrument", "work_expense").order_by("-actual_day", "-pk")[:50]
    ]
    if request.GET.get("history") == "1":
        return JsonResponse({"assays": items})
    return JsonResponse({"assays": items, "expenses": available_expenses(request.user)})


@staff_api("POST")
def api_assays_calc_ta(request, body):
    pair = calculate_annealing_pair(
        body.get("forward", ""),
        body.get("reverse", ""),
        body.get("polymerase", "taq"),
    )
    g_min = body.get("gradient_min_c") or pair["suggested_gradient"]["min_c"]
    g_max = body.get("gradient_max_c") or pair["suggested_gradient"]["max_c"]
    cycler = body.get("cycler_type", "c1000")
    gradient = calculate_gradient_layout(g_min, g_max, cycler)
    return JsonResponse({"pair": pair, "gradient": gradient})


@staff_api("POST")
def api_assays_calc_mix(request, body):
    result = calculate_vniir_master_mix(
        body.get("components", []),
        body.get("total_rxn", 104),
        body.get("reaction_volume_ul", 20),
        body.get("dna_volume_ul", 4),
        body.get("split_tubes", 2),
    )
    return JsonResponse(result)


def _booking_time(value):
    if not isinstance(value, str) or "T" not in value:
        raise ValidationError("Укажите дату и время.")
    try:
        dt = datetime.fromisoformat(value)
        return timezone.make_aware(dt) if timezone.is_naive(dt) else dt
    except (ValueError, OverflowError) as exc:
        raise ValidationError("Неверная дата или время.") from exc


@staff_api("GET", "POST")
def api_equipment(request, body=None):
    if request.method == "POST":
        instrument_id = body.get("instrument_id")
        if type(instrument_id) is not int or not 0 < instrument_id < 2**63:
            raise ValidationError("Выберите прибор.")
        purpose = body.get("purpose", "")
        if not isinstance(purpose, str) or not purpose.strip():
            raise ValidationError("Укажите цель записи.")
        booking = InstrumentBooking.objects.create(
            instrument_id=instrument_id,
            user=request.user,
            start_time=_booking_time(body.get("start_time")),
            end_time=_booking_time(body.get("end_time")),
            purpose=purpose.strip(),
        )
        return JsonResponse({"id": booking.pk, "status": "booked"}, status=201)

    instruments = [
        {
            "id": i.pk,
            "name": i.name,
            "code": i.code,
            "room": i.room or "—",
            "kind": i.get_kind_display(),
            "gradient_axis": i.gradient_axis,
            "gradient_label": i.get_gradient_axis_display(),
            "status": i.status,
            "status_label": i.get_status_display(),
            "notes": i.notes,
        }
        for i in Instrument.objects.all()
    ]
    bookings = [
        {
            "id": b.pk,
            "instrument_id": b.instrument_id,
            "instrument": b.instrument.name,
            "user": b.user.username,
            "start_time": timezone.localtime(b.start_time).isoformat(),
            "end_time": timezone.localtime(b.end_time).isoformat(),
            "purpose": b.purpose,
        }
        for b in InstrumentBooking.objects.filter(end_time__gt=timezone.now())
        .select_related("instrument", "user").order_by("start_time", "pk")[:100]
    ]
    return JsonResponse({
        "instruments": instruments, "bookings": bookings,
        "time_zone": timezone.get_current_timezone_name(),
    })


def _extraction_team(batch):
    if not batch.extraction_marks:
        return batch.extracted_by.username
    mark = batch.extraction_marks[0]
    names = [u.username for u in mark.teammates.all()]
    if mark.actor_participated:
        names.append(mark.actor.username)
    return ", ".join(sorted(names))


@staff_api("GET")
def api_natcenter(request):
    qs = NatCenterBatch.objects.filter(extracted_on__isnull=False).select_related("sample", "extracted_by", "accession").prefetch_related(
        Prefetch("aliquots", queryset=NatCenterAliquot.objects.select_related("storage_place", "source_block")),
        Prefetch("events", queryset=NatCenterStageEvent.objects.filter(
            stage="extraction", status="done", current=True,
        ).select_related("actor").prefetch_related("teammates"), to_attr="extraction_marks"),
    )
    status = request.GET.get("status", "")
    if status:
        qs = qs.filter(qc_status=status)
    query = request.GET.get("q", "").strip()
    if query:
        qs = qs.annotate(sample_code=Concat("sample__series", Value(" №"), "sample__number"))
        fields = (
            "crop", "sample_code", "intake_code", "accession__variety", "accession__catalog_number", "extraction_method", "extracted_by__username",
            "aliquots__storage_place__name", "aliquots__source_block__name",
            "aliquots__label", "aliquots__well_position",
        )
        # В SQLite LIKE без учёта регистра работает только для ASCII.
        lookup = "icontains"
        if connection.vendor == "sqlite":
            lookup = "iregex"
            query = re.escape(query)
        conditions = Q()
        for field in fields:
            conditions |= Q(**{f"{field}__{lookup}": query})
        qs = qs.filter(conditions).distinct()
    paginator = Paginator(qs.order_by("-extracted_on", "-pk"), 25)
    page = paginator.get_page(request.GET.get("page", 1))
    batches = [
        {
            "id": b.pk,
            "crop": b.crop,
            "sample": b.display_code,
            "catalog_number": b.accession.catalog_number if b.accession_id else "",
            "variety": b.accession.variety if b.accession_id else "",
            "extraction_method": b.extraction_method or "—",
            "extracted_on": b.extracted_on.isoformat(),
            "extracted_by": _extraction_team(b),
            "concentration_ng_ul": str(b.concentration_ng_ul) if b.concentration_ng_ul is not None else "—",
            "ratio_260_280": str(b.ratio_260_280) if b.ratio_260_280 is not None else "—",
            "ratio_260_230": str(b.ratio_260_230) if b.ratio_260_230 is not None else "—",
            "qc_status": b.qc_status,
            "qc_status_label": b.get_qc_status_display(),
            "notes": b.notes,
            "aliquots": [
                {
                    "id": a.pk,
                    "label": a.label,
                    "volume_ul": str(a.volume_ul),
                    "concentration_ng_ul": str(a.concentration_ng_ul) if a.concentration_ng_ul is not None else "—",
                    "storage_place": a.storage_place.name if a.storage_place_id else "—",
                    "source_block": a.source_block.name if a.source_block_id else "—",
                    "well_position": a.well_position or "—",
                }
                for a in b.aliquots.all()
            ],
        }
        for b in page
    ]
    return JsonResponse({
        "batches": batches,
        "total": paginator.count,
        "pages": paginator.num_pages,
        "page": page.number,
        "statuses": [{"value": value, "label": label} for value, label in NatCenterBatch.QCStatus.choices],
    })


@staff_api("GET")
def api_knowledge(request):
    module_filter = request.GET.get("module")
    qs = KnowledgeArticle.objects.visible_to(request.user).select_related("author", "verified_by")
    if module_filter:
        qs = qs.verified().filter(Q(context_module=module_filter) | Q(context_module="all"))
    articles = [
        {
            "id": a.pk,
            "title": a.title,
            "category": a.category,
            "category_label": a.get_category_display(),
            "context_module": a.context_module,
            "kind": a.kind,
            "kind_label": a.get_kind_display(),
            "summary": a.summary,
            "content": a.content,
            "infographic_url": a.infographic_url,
            "is_verified": a.is_confirmed,
            "verified_by": a.verified_by.get_username() if a.is_confirmed else None,
            "verified_at": a.verified_at.isoformat() if a.is_confirmed else None,
            "author": a.author.username if a.author_id else "Лаборатория",
        }
        for a in qs
    ]
    return JsonResponse({"articles": articles})
