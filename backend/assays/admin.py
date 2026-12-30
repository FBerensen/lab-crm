from django.contrib import admin, messages
from lab.admin import CaptureAdmin, export_csv
from lab.models import lead
from .models import AssaySetup, AssayComponent
from .services import export_assay_to_author_folder


class AssayComponentInline(admin.TabularInline):
    model = AssayComponent
    extra = 3
    fields = ("position", "name", "reagent_hint", "unit_mode", "stock_conc", "final_conc", "volume_per_rxn_ul", "lot")


@admin.action(description="Сохранить бланк ВИР (XLSX) в папку автора")
def export_to_author_folder(modeladmin, request, queryset):
    saved = []
    for assay in queryset:
        path = export_assay_to_author_folder(assay)
        saved.append(path)
    modeladmin.message_user(
        request,
        f"Сохранено файлов в папку автора: {len(saved)} ({', '.join(saved[:3])})",
        level=messages.SUCCESS,
    )


class AssaySetupAdmin(CaptureAdmin):
    list_display = (
        "id", "actual_day", "assay_type", "title", "protocol_preset",
        "total_reactions_with_extra", "split_tubes", "annealing_temp_c",
        "instrument", "actor", "journal_file_path",
    )
    list_filter = ("assay_type", "actual_day", "polymerase_kind", "instrument")
    search_fields = ("title", "protocol_preset", "forward_primer_seq", "reverse_primer_seq", "program_1", "program_2")
    readonly_fields = ("document", "actor", "created_at", "journal_file_path")
    inlines = (AssayComponentInline,)
    actions = (export_to_author_folder, export_csv)

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        return qs if lead(request.user) else qs.filter(actor=request.user)

    def has_add_permission(self, request):
        return request.user.is_active and request.user.is_staff

    def has_change_permission(self, request, obj=None):
        if not request.user.is_active or not request.user.is_staff:
            return False
        if obj is None:
            return True
        return obj.actor_id == request.user.pk or lead(request.user)


def install(site):
    if not site.is_registered(AssaySetup):
        site.register(AssaySetup, AssaySetupAdmin)
