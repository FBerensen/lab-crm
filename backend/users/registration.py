"""Заявка на регистрацию в CRM. Назначение прав остаётся у администратора."""
from django.db import IntegrityError, transaction
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods

from .forms import RegistrationForm
from .models import Laboratory, LaboratoryMembership


@never_cache
@sensitive_post_parameters("password1", "password2")
@require_http_methods(["GET", "POST"])
def register(request):
    if request.user.is_authenticated:
        return redirect("/")
    form = RegistrationForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        try:
            with transaction.atomic():
                laboratory = Laboratory.objects.select_for_update().get(
                    pk=form.cleaned_data["laboratory"].pk, registration_open=True,
                )
                user = form.save(commit=False)
                user.is_active = user.is_staff = user.is_superuser = False
                user.save()
                LaboratoryMembership.objects.create(user=user, laboratory=laboratory, pending=True)
        except Laboratory.DoesNotExist:
            form.add_error("laboratory", "Регистрация в этой лаборатории закрыта.")
        except IntegrityError:
            if not form._meta.model.objects.filter(username=form.cleaned_data["username"]).exists():
                raise
            form.add_error("username", "Этот логин уже занят. Выберите другой.")
        else:
            request.session["registration_sent"] = True
            return redirect("lab_register")
    sent = request.method == "GET" and request.session.pop("registration_sent", False)
    return render(request, "lab/register.html", {
        "form": form, "sent": sent, "available": Laboratory.objects.filter(registration_open=True).exists(),
    })
