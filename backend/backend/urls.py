import os
from django.contrib import admin
from django.contrib.auth.views import LogoutView
from django.shortcuts import redirect
from django.urls import include, path
from api import views as api_views
from api.access import LabLoginView
from assays.records import download_copy
from users.registration import register
from worklog.consumables import consumables
from microplants.labels import qr_label

ADMIN_URL = os.getenv("DJANGO_ADMIN_URL", "admin/").lstrip("/")
if not ADMIN_URL.endswith("/"):
    ADMIN_URL += "/"

urlpatterns = [
    path("healthz/", api_views.healthz_view, name="healthz"),
    path("api/register/", register, name="lab_register"),
    path("api/login/", LabLoginView.as_view(), name="lab_login"),
    path("api/logout/", LogoutView.as_view(next_page="/"), name="lab_logout"),
    path("api/electrophoresis/", include("electrophoresis.urls")),
    path("api/assays/<int:pk>/copy/", download_copy, name="assay_copy"),
    path("api/passports/", include("samples.urls")),
    path("api/worklog/<int:work_id>/consumables/", consumables, name="work_consumables"),
    path("api/worklog/form-stock/", api_views.form_stock, name="form_stock"),
    path("api/microplants/<uuid:token>/qr/", qr_label, name="plant_qr"),
    path("api/microplants/", include("microplants.urls")),
    path("api/", include("api.urls")),
    path("", lambda request: redirect(f"/{ADMIN_URL}")),
    path(ADMIN_URL, admin.site.urls),
]
