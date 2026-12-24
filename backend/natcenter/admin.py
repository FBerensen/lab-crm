from django.contrib import admin
from lab.admin import CaptureAdmin, export_csv
from lab.models import lead
from .models import NatCenterBatch, NatCenterAliquot


def _can_edit_batch(user, batch):
    return (
        user.is_active and user.is_staff
        and (batch is None or user.pk in (batch.registered_by_id, batch.extracted_by_id) or lead(user))
    )


class NatCenterAliquotInline(admin.TabularInline):
    model = NatCenterAliquot
    extra = 1
    fields = ("label", "volume_ul", "concentration_ng_ul", "storage_place", "source_block", "well_position")

    def has_view_permission(self, request, obj=None):
        return request.user.is_active and request.user.is_staff

    def has_add_permission(self, request, obj):
        return _can_edit_batch(request.user, obj)

    def has_change_permission(self, request, obj=None):
        return _can_edit_batch(request.user, obj)

    def has_delete_permission(self, request, obj=None):
        return _can_edit_batch(request.user, obj) and super().has_delete_permission(request, obj)


class NatCenterBatchAdmin(CaptureAdmin):
    capture_actor = False

    def get_readonly_fields(self, request, obj=None):
        fields = ["extracted_by"]
        if obj:
            fields.extend(["registered_by", "display_code", "sample", "accession", "verified_by", "verified_at"])
            if obj.accession_id:
                fields.append("crop")
            if obj.intake_key or obj.events.filter(stage="extraction").exists():
                fields.append("extracted_on")
            if obj.events.filter(stage="measurement").exists():
                fields.append("concentration_ng_ul")
        return fields

    @admin.display(description="Код образца")
    def display_code(self, obj):
        return obj.display_code

    list_select_related = ("sample", "extracted_by", "accession")
    list_display = (
        "id", "crop", "display_code", "accession", "extraction_method", "extracted_on",
        "concentration_ng_ul", "ratio_260_280", "qc_status", "extracted_by",
    )
    list_filter = ("crop", "qc_status", "extraction_method", "extracted_on")
    search_fields = (
        "crop", "intake_code", "accession__catalog_number", "accession__variety", "sample__series", "sample__number", "extraction_method", "notes",
        "aliquots__label", "aliquots__storage_place__name", "aliquots__source_block__name",
        "aliquots__well_position",
    )
    inlines = (NatCenterAliquotInline,)
    actions = (export_csv,)

    def has_add_permission(self, request):
        return request.user.is_active and request.user.is_staff

    def has_change_permission(self, request, obj=None):
        return _can_edit_batch(request.user, obj)

    def save_model(self, request, obj, form, change):
        if not change:
            obj.extracted_by = request.user
            obj.registered_by = request.user
        else:
            # Форма могла быть открыта до отметки коллеги в журнале.
            current = NatCenterBatch.objects.select_for_update().get(pk=obj.pk)
            obj.revision = current.revision + 1
            obj.extracted_by_id = current.extracted_by_id
            if current.accession_id:
                obj.crop = current.crop
                obj.accession_id = current.accession_id
                obj.verified_by_id = current.verified_by_id
                obj.verified_at = current.verified_at
            if current.intake_key:
                obj.extracted_on = current.extracted_on
            if current.events.filter(stage="measurement").exists():
                obj.concentration_ng_ul = current.concentration_ng_ul
        super().save_model(request, obj, form, change)


def install(site):
    if not site.is_registered(NatCenterBatch):
        site.register(NatCenterBatch, NatCenterBatchAdmin)
