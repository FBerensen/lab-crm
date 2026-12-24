from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.auth.admin import UserAdmin
from django.db.models import Count, Q
from django.urls import reverse
from django.utils.html import format_html

from .forms import StaffChangeForm, StaffCreationForm
from .models import Laboratory, LaboratoryMembership


class LaboratoryAdmin(admin.ModelAdmin):
    list_display = ("name", "registration_open", "staff_count", "pending_count")
    list_filter = ("registration_open",)
    search_fields = ("name",)

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(
            active_count=Count("memberships", filter=Q(memberships__user__is_active=True, memberships__pending=False)),
            awaiting_count=Count("memberships", filter=Q(memberships__pending=True)),
        )

    @admin.display(description="Активные сотрудники", ordering="active_count")
    def staff_count(self, obj):
        return format_html('<a href="{}?lab_membership__laboratory__id__exact={}&amp;is_active__exact=1">{}</a>',
                           reverse("admin:auth_user_changelist"), obj.pk, obj.active_count)

    @admin.display(description="Заявки", ordering="awaiting_count")
    def pending_count(self, obj):
        return format_html('<a href="{}?lab_membership__laboratory__id__exact={}&amp;lab_membership__pending__exact=1">{}</a>',
                           reverse("admin:auth_user_changelist"), obj.pk, obj.awaiting_count)


class StaffAdmin(UserAdmin):
    add_form = StaffCreationForm
    form = StaffChangeForm
    add_fieldsets = UserAdmin.add_fieldsets + (("Лаборатория", {"fields": ("laboratory",)}),)
    fieldsets = (
        UserAdmin.fieldsets[0],
        ("Лаборатория", {"fields": ("laboratory",)}),
        *UserAdmin.fieldsets[1:],
    )
    list_display = ("username", "last_name", "first_name", "laboratory_name", "account_state", "is_staff")
    list_filter = ("lab_membership__laboratory", "lab_membership__pending", *UserAdmin.list_filter)
    list_select_related = ("lab_membership__laboratory",)

    @admin.display(description="Лаборатория", ordering="lab_membership__laboratory__name")
    def laboratory_name(self, user):
        membership = getattr(user, "lab_membership", None)
        return membership.laboratory if membership else None

    @admin.display(description="Статус")
    def account_state(self, user):
        membership = getattr(user, "lab_membership", None)
        if membership and membership.pending:
            return "Заявка"
        return "Активен" if user.is_active else "Отключён"

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        laboratory = form.cleaned_data.get("laboratory")
        if laboratory:
            values = {"laboratory": laboratory}
            if obj.is_active:
                values["pending"] = False
            LaboratoryMembership.objects.update_or_create(user=obj, defaults=values)


def install(site):
    site.register(Laboratory, LaboratoryAdmin)
    user = get_user_model()
    if site.is_registered(user):
        site.unregister(user)
    site.register(user, StaffAdmin)
