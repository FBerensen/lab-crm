"""Редактирование фактических сведений по отдельной пробе."""
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.http import JsonResponse
from django.utils import timezone

from lab.models import Sample
from natcenter.registration import _text
from worklog.modules.expenses import record
from .access import sample_api
from .modules.batch import can_edit_samples
from .record_models import SamplePreparation


def describe(sample):
    info = getattr(sample, "preparation", None)
    return {
        "sample_type": sample.sample_type,
        "extraction_method": info.extraction_method if info else "",
        "extracted_on": info.extracted_on if info else None,
        "rnase": info.rnase if info else None,
        "solvent": info.solvent if info else "",
        "updated_by": info.updated_by.get_username() if info else "",
        "updated_at": timezone.localtime(info.updated_at) if info else None,
        "revision": info.revision if info else 0,
    }


@sample_api("POST")
def update(request, body, *, sample_id):
    if not can_edit_samples(request.user):
        return JsonResponse({"error": "Нет прав на изменение паспорта."}, status=403)
    conflict = JsonResponse({"error": "Данные пробы уже изменились. Обновите паспорт."}, status=409)
    try:
        with transaction.atomic():
            sample = Sample.objects.select_for_update().filter(pk=sample_id).first()
            if not sample:
                return JsonResponse({"error": "Паспорт не найден."}, status=404)
            info = getattr(sample, "preparation", None) or SamplePreparation(sample=sample)
            if type(body.get("revision")) is not int or body["revision"] != info.revision:
                return conflict
            sample_type = _text(body["sample_type"], "Способ отбора", 16, required=False)
            Sample._meta.get_field("sample_type").clean(sample_type, sample)
            info.extraction_method = _text(body["extraction_method"], "Метод выделения ДНК", 160, required=False)
            info.solvent = _text(body["solvent"], "Растворитель", 160, required=False)
            if body["rnase"] is not None and type(body["rnase"]) is not bool:
                raise ValidationError("Проверьте отметку об очистке.")
            info.rnase = body["rnase"]
            date = body["extracted_on"]
            if date is not None and not isinstance(date, str):
                raise ValidationError("Проверьте дату выделения.")
            info.extracted_on = date or None
            info.updated_by = request.user
            info.revision += 1
            info.full_clean()
            if info.extracted_on and (info.extracted_on > timezone.localdate() or
                                      sample.sampling_date and info.extracted_on < sample.sampling_date):
                raise ValidationError("Дата выделения не может быть в будущем или раньше даты отбора.")
            info.save()
            if sample_type != sample.sample_type:
                sample.sample_type = sample_type
                sample.save(update_fields=["sample_type"])
            record(request.user, sample, {"действие": "Данные пробы", "код": sample.code, "версия": info.revision})
            return JsonResponse(describe(sample))
    except IntegrityError:
        return conflict
