from django.contrib import admin
from lab.admin import CaptureAdmin, export_csv
from lab.models import lead
from .models import NatCenterBatch, NatCenterAliquot


def _can_edit_batch(user, batch):
    return (
        user.is_active and user.is_staff
        and (batch is None or batch.extracted_by_id == user.pk or lead(user))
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
    readonly_fields = ("extracted_by",)
    list_select_related = ("sample", "extracted_by")
    list_display = (
        "id", "crop", "sample", "extraction_method", "extracted_on",
        "concentration_ng_ul", "ratio_260_280", "qc_status", "extracted_by",
    )
    list_filter = ("crop", "qc_status", "extraction_method", "extracted_on")
    search_fields = (
        "crop", "sample__series", "sample__number", "extraction_method", "notes",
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
        super().save_model(request, obj, form, change)


def install(site):
    if not site.is_registered(NatCenterBatch):
        site.register(NatCenterBatch, NatCenterBatchAdmin)
