"""Доступ к API по штатной сессии сотрудников Django Admin."""
import json
from decimal import InvalidOperation
from functools import wraps

from django.contrib import admin
from django.core.exceptions import ValidationError
from django.http import JsonResponse
from django.middleware.csrf import get_token
from django.urls import reverse
from django.views.csrf import csrf_failure as django_csrf_failure
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods


@never_cache
@require_GET
def session(request):
    allowed = admin.site.has_permission(request)
    data = {"authenticated": allowed, "login_url": reverse("admin:login")}
    if allowed:
        data.update(
            username=request.user.get_username(),
            csrf_token=get_token(request),
            admin_url=reverse("admin:index"),
            logout_url=reverse("admin:logout"),
        )
    return JsonResponse(data)


def csrf_failure(request, reason=""):
    if request.path_info.startswith("/api/"):
        return JsonResponse(
            {"error": "Обновите страницу и повторите действие.", "code": "csrf"},
            status=403,
        )
    return django_csrf_failure(request, reason=reason)


def staff_api(*methods, multipart=False):
    """Проверить сессию до чтения данных. Для POST передать объект JSON."""
    def decorate(view):
        @never_cache
        @require_http_methods(methods)
        @wraps(view)
        def wrapper(request, **kwargs):
            if not request.user.is_authenticated:
                return JsonResponse({"error": "Войдите в систему."}, status=401)
            if not admin.site.has_permission(request):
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
