"""Сессия Django и разграничение доступа к разделам LabCRM."""
import json
from decimal import InvalidOperation
from functools import wraps

from django.conf import settings
from django.contrib import admin
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.views import LoginView
from django.core.exceptions import ValidationError
from django.http import JsonResponse
from django.middleware.csrf import get_token
from django.urls import reverse
from django.views.csrf import csrf_failure as django_csrf_failure
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods

from lab.models import lead
from users.models import LaboratoryMembership


def has_natcenter_access(user):
    return user.is_active and user.is_authenticated and user.groups.filter(name="Наццентр").exists()


class LabLoginForm(AuthenticationForm):
    def confirm_login_allowed(self, user):
        super().confirm_login_allowed(user)
        if not user.is_staff and not has_natcenter_access(user):
            raise self.get_invalid_login_error()


class LabLoginView(LoginView):
    authentication_form = LabLoginForm
    template_name = "lab/login.html"
    next_page = "/"

    def get_success_url(self):
        if not self.request.user.is_staff:
            return "/natcenter"
        return super().get_success_url()


@never_cache
@require_GET
def session(request):
    staff = admin.site.has_permission(request)
    natcenter_only = not staff and has_natcenter_access(request.user)
    data = {
        "authenticated": staff or natcenter_only,
        "natcenter_only": natcenter_only,
        "login_url": reverse("lab_login"),
        "registration_url": reverse("lab_register"),
    }
    if data["authenticated"]:
        data.update(
            username=request.user.get_username(),
            laboratory=LaboratoryMembership.objects.filter(
                user=request.user, pending=False,
            ).values_list("laboratory__name", flat=True).first(),
            csrf_token=get_token(request),
            logout_url=reverse("admin:logout" if staff else "lab_logout"),
        )
    if staff:
        from equipment.schedule import service_due_count
        data["service_due"] = service_due_count()
        data["admin_url"] = reverse("admin:index")
        data["microplants_origin"] = settings.CRM_PUBLIC_URL
        data["demo"] = getattr(settings, "LAB_DEMO", False)
        data["demo_wifi"] = getattr(settings, "LAB_DEMO_WIFI", False)
        data["natcenter_supervisor"] = lead(request.user)
        if data["natcenter_supervisor"]:
            data["reports_unread"] = request.user.natcenter_inbox.filter(
                read_at__isnull=True, recipient__groups__name="Руководители",
            ).count()
        if request.user.is_superuser:
            data["laboratories_url"] = reverse("admin:lab_laboratory_changelist")
            data["account_url"] = reverse("admin:auth_user_change", args=[request.user.pk])
    return JsonResponse(data)


def csrf_failure(request, reason=""):
    if request.path_info.startswith("/api/"):
        return JsonResponse(
            {"error": "Обновите страницу и повторите действие.", "code": "csrf"},
            status=403,
        )
    return django_csrf_failure(request, reason=reason)


def staff_api(*methods, multipart=False, natcenter=False):
    """Доступ сотрудников. Отдельные маршруты журнала доступны также группе «Наццентр»."""
    def decorate(view):
        @never_cache
        @require_http_methods(methods)
        @wraps(view)
        def wrapper(request, **kwargs):
            if not request.user.is_authenticated:
                return JsonResponse({"error": "Войдите в систему."}, status=401)
            if not admin.site.has_permission(request) and not (natcenter and has_natcenter_access(request.user)):
                return JsonResponse({"error": "Требуется доступ сотрудника.", "code": "staff_required"}, status=403)
            if request.method != "POST":
                return view(request, **kwargs)
            if multipart:
                if request.content_type != "multipart/form-data":
                    return JsonResponse({"error": "Прикрепите файл."}, status=415)
                return view(request, **kwargs)
            if request.content_type != "application/json":
                return JsonResponse({"error": "Ожидается application/json."}, status=415)
            try:
                body = json.loads(request.body)
            except (ValueError, RecursionError):
                return JsonResponse({"error": "Некорректный JSON."}, status=400)
            if not isinstance(body, dict):
                return JsonResponse({"error": "Ожидается объект JSON."}, status=400)
            try:
                return view(request, body, **kwargs)
            except ValidationError as exc:
                return JsonResponse({"error": " ".join(exc.messages)}, status=400)
            except (TypeError, ValueError, KeyError, OverflowError, InvalidOperation):
                return JsonResponse({"error": "Проверьте значения полей."}, status=400)

        return wrapper
    return decorate
