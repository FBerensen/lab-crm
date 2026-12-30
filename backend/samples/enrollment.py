"""Регистрация паспорта и сверка уже заведённых карточек Наццентра."""
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import F
from django.http import JsonResponse
from django.utils import timezone

from api.access import staff_api
from lab.models import MaterialPassport, NatCenterBatch as Batch, Project, Sample, lead
from natcenter.registration import _catalog_lookup, _key, _text
from worklog.modules.expenses import record
from .modules.batch import can_edit_samples
from .access import sample_api, visible_samples
from .modules.projects import add_projects, build_sample, graph_lock
from .passports import _identity, page_data


def _id(value):
    if type(value) is not int or not 0 < value < 2**63:
        raise ValidationError("Выберите запись из списка.")
    return value


def _denied():
    return JsonResponse({"error": "У вас нет прав на изменение этой карточки."}, status=403)


def _conflict():
    return JsonResponse({"error": "Карточка изменилась. Обновите страницу и повторите сверку."}, status=409)


@staff_api("GET", "POST")
def options(request, body=None):
    if not can_edit_samples(request.user):
        return _denied()
    if body is not None:
        if not lead(request.user):
            return _denied()
        title = _text(body.get("title"), "Название проекта", 240)
        kind = _text(body.get("kind"), "Тип проекта", 40)
        with transaction.atomic():
            graph_lock()
            if Project.objects.filter(title=title, kind=kind).exists():
                raise ValidationError("Такой проект уже есть. Выберите его из списка.")
            project = Project(title=title, kind=kind, manager=request.user)
            project.full_clean()
            project.save()
            record(request.user, project, {"действие": "Создан проект"})
        return JsonResponse({"id": project.pk, "title": project.title, "kind": project.kind}, status=201)
    return JsonResponse({
        "projects": list(Project.objects.order_by("title", "pk").values("id", "title", "kind")),
        "project_kinds": [key for key, _ in Project._meta.get_field("kind").choices],
        "kinds": [key for key, _ in Sample._meta.get_field("kind").choices],
        "can_create_project": lead(request.user), "today": timezone.localdate(),
    })


@sample_api("POST")
def attach_project(request, body, *, sample_id):
    if not can_edit_samples(request.user):
        return _denied()
    changed = add_projects([sample_id], [_id(body.get("project"))], request.user)
    return JsonResponse({"changed": bool(changed)})


def _candidates(batch):
    # Совпадение сорта недостаточно: руководитель явно выбирает один паспорт.
    return Sample.objects.filter(
        material_passport__vir_catalogue_number=batch.accession.catalog_number,
        natcenter_records__isnull=True,
    ).select_related("project", "material_passport").order_by("series", "number", "pk")


@staff_api("GET")
def candidates(request, batch_id):
    if not lead(request.user):
        return _denied()
    batch = Batch.objects.select_related("accession").filter(pk=batch_id, sample=None).first()
    if not batch or not batch.accession_id:
        return _conflict()
    samples = _candidates(batch)
    term = request.GET.get("series", "").strip()
    if term:
        samples = samples.filter(series=term)
    return JsonResponse(page_data(samples, request.GET.get("page"), lambda s: {
        **_identity(s), "species": s.material_passport.species, "project": s.project.title,
        "vir": s.material_passport.vir_catalogue_number, "compatible": _key(s.material_passport.species) == _key(batch.crop),
    }, 10))


def _create(body, batch, user):
    projects = body.get("projects")
    if not isinstance(projects, list) or not 1 <= len(projects) <= 100:
        raise ValidationError("Выберите хотя бы один проект.")
    parent = None
    if body.get("parent") is not None:
        parent = visible_samples(user).filter(pk=_id(body["parent"])).first()
        if not parent or batch:
            raise ValidationError("Проверьте исходную пробу.")
    material = parent.material_passport if parent else None
    if not parent:
        origin = _text(body.get("origin", ""), "Происхождение", 2000, required=False)
        crop = _text(body.get("crop", ""), "Культура", 120, required=False)
        vir = _text(body.get("vir", ""), "№ ВИР", 80, required=False)
        if batch:
            crop, vir = batch.crop, batch.accession.catalog_number
        elif vir:
            entry = _catalog_lookup(crop, vir)
            crop = entry.crop
        if origin or crop or vir:
            material = MaterialPassport.objects.create(species=crop, vir_catalogue_number=vir, origin=origin)
    sample = build_sample(
        project=[_id(item) for item in projects], material_passport=material, parent=parent,
        series=_text(body.get("series"), "Серия", 5), number=_text(body.get("number"), "Номер", 20),
        kind=_text(body.get("kind"), "Тип материала", 60),
        sample_type=_text(body.get("sample_type", ""), "Способ отбора", 16, required=False),
        note=_text(body.get("note", ""), "Примечание", 2000, required=False),
        sampling_location=_text(body.get("sampling_location", ""), "Место отбора", 500, required=False),
        sampling_date=body.get("sampling_date") or None, received_in_lab_date=body.get("received") or None,
    )
    sample.full_clean()
    same_code = Batch.objects.filter(intake_key=_key(sample.code))
    if batch:
        same_code = same_code.exclude(pk=batch.pk)
    if same_code.exists():
        raise ValidationError("Этот код занят в Наццентре. Откройте карточку из списка без паспорта.")
    sample.save()
    return sample


@staff_api("POST")
def enroll(request, body):
    if not can_edit_samples(request.user):
        return _denied()
    if body.get("batch") is not None and not lead(request.user):
        return _denied()
    try:
        with transaction.atomic():
            graph_lock()
            batch = None
            if body.get("batch") is not None:
                batch = Batch.objects.select_for_update().filter(pk=_id(body["batch"]), sample=None).first()
                if not batch or not batch.accession_id or type(body.get("revision")) is not int or (
                    batch.revision != body["revision"] or batch.accession.catalog_number != body.get("vir")
                    or batch.crop != body.get("crop") or _key(batch.crop) != batch.accession.crop_key
                ):
                    return _conflict()
            existing = body.get("sample") is not None
            if existing:
                if not batch:
                    raise ValidationError("Не выбрана карточка Наццентра.")
                sample_id = _id(body["sample"])
                sample = Sample.objects.select_for_update().filter(pk=sample_id).first()
                if not sample or sample.code != body.get("code") or not _candidates(batch).filter(pk=sample_id).exists():
                    return _conflict()
                # Одинаковые номера могут относиться к разным культурам.
                if _key(sample.material_passport.species) != _key(batch.crop):
                    raise ValidationError("Культура в паспорте не совпадает. Проверьте вид и номер ВИР.")
            else:
                sample = _create(body, batch, request.user)
                record(request.user, sample, {"действие": "Регистрация паспорта", "код": sample.code})
            if batch:
                updated = Batch.objects.filter(pk=batch.pk, revision=batch.revision, sample=None).update(
                    sample=sample, revision=F("revision") + 1,
                )
                if not updated:
                    transaction.set_rollback(True)
                    return _conflict()
                record(request.user, sample, {"действие": "Привязка Наццентра", "код": batch.display_code})
            return JsonResponse(_identity(sample), status=200 if existing else 201)
    except IntegrityError:
        return JsonResponse({"error": "Код уже используется. Обновите реестр."}, status=409)
