from urllib.parse import urlsplit

from django import forms
from django.contrib import admin
from django.core.validators import URLValidator
from django.utils import timezone

from lab.admin import CaptureAdmin
from lab.models import lead

from .models import CONFIRMED, KnowledgeArticle


class KnowledgeArticleForm(forms.ModelForm):
    class Meta:
        model = KnowledgeArticle
        fields = "__all__"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Seeded records may have a legacy flag but no review by a person.
        self.initial["is_verified"] = self.instance.is_confirmed

    def clean_infographic_url(self):
        value = self.cleaned_data["infographic_url"]
        if value:
            URLValidator(schemes=["https"])(value)
            if urlsplit(value).username is not None:
                raise forms.ValidationError("Укажите ссылку без логина и пароля.")
        return value


class ReviewFilter(admin.SimpleListFilter):
    title = "Статус проверки"
    parameter_name = "confirmed"

    def lookups(self, request, model_admin):
        return (("yes", "Проверено"), ("no", "Требует проверки"))

    def queryset(self, request, queryset):
        if self.value() == "yes":
            return queryset.verified()
        if self.value() == "no":
            return queryset.exclude(CONFIRMED)
        return queryset


class KnowledgeArticleAdmin(CaptureAdmin):
    form = KnowledgeArticleForm
    capture_actor = False
    list_display = ("title", "kind", "category", "context_module", "review_status", "author", "verified_by", "verified_at")
    list_filter = ("kind", "category", "context_module", ReviewFilter)
    search_fields = ("title", "summary", "content")
    list_select_related = ("author", "verified_by")

    @admin.display(boolean=True, description="Проверено")
    def review_status(self, obj):
        return obj.is_confirmed

    def get_queryset(self, request):
        return super().get_queryset(request).visible_to(request.user)

    def get_exclude(self, request, obj=None):
        return () if lead(request.user) else ("is_verified",)

    def get_readonly_fields(self, request, obj=None):
        fields = ("verified_by", "verified_at", "created_at")
        return fields if lead(request.user) else ("author", "review_status", *fields)

    def has_add_permission(self, request):
        return request.user.is_active and request.user.is_staff

    def has_change_permission(self, request, obj=None):
        if not request.user.is_active or not request.user.is_staff:
            return False
        return obj is None or obj.author_id == request.user.pk or lead(request.user)

    def save_model(self, request, obj, form, change):
        if not lead(request.user):
            obj.author = request.user
            obj.is_verified = False
        elif not change and not obj.author_id:
            obj.author = request.user
        if not obj.is_verified:
            obj.verified_by = None
            obj.verified_at = None
        elif form.has_changed() or not obj.is_confirmed:
            obj.verified_by = request.user
            obj.verified_at = timezone.now()
        super().save_model(request, obj, form, change)


def install(site):
    if not site.is_registered(KnowledgeArticle):
        site.register(KnowledgeArticle, KnowledgeArticleAdmin)
