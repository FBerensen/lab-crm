from django.contrib import admin
from lab.admin import CaptureAdmin, export_csv
from lab.models import lead
from .models import Instrument, InstrumentBooking, InstrumentService


class InstrumentAdmin(CaptureAdmin):
    capture_actor = False
    list_display = ("name", "code", "section_name", "kind", "room", "gradient_axis", "status")
    list_filter = ("kind", "status", "service_required", "gradient_axis")
    search_fields = ("name", "code", "room")

    @admin.display(description="Раздел расписания")
    def section_name(self, obj):
        return Instrument.Section(obj.section).label

    def has_add_permission(self, request):
        return lead(request.user)

    def has_change_permission(self, request, obj=None):
        return lead(request.user)


class InstrumentBookingAdmin(CaptureAdmin):
    capture_actor = False
    list_display = ("instrument", "activity", "user", "start_time", "end_time", "purpose", "task")
    list_filter = ("instrument", "activity", "user", "start_time")
    search_fields = ("purpose", "instrument__name", "user__username")
    actions = (export_csv,)

    def has_add_permission(self, request):
        return request.user.is_active and request.user.is_staff

    def has_change_permission(self, request, obj=None):
        if not request.user.is_active or not request.user.is_staff:
            return False
        if obj is None:
            return True
        return obj.user_id == request.user.pk or lead(request.user)

    def get_readonly_fields(self, request, obj=None):
        return ("checklist",) if lead(request.user) else ("user", "checklist")

    def save_model(self, request, obj, form, change):
        if not lead(request.user) or not obj.user_id:
            obj.user = request.user
        super().save_model(request, obj, form, change)


class InstrumentServiceAdmin(admin.ModelAdmin):
    list_display = ("instrument", "performed_on", "performed_by", "recorded_at")
    list_filter = ("instrument", "performed_on")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


def install(site):
    if not site.is_registered(Instrument):
        site.register(Instrument, InstrumentAdmin)
    if not site.is_registered(InstrumentBooking):
        site.register(InstrumentBooking, InstrumentBookingAdmin)
    if not site.is_registered(InstrumentService):
        site.register(InstrumentService, InstrumentServiceAdmin)
