from django.urls import path
from registry import views as registry
from . import access, views

urlpatterns = [
    path("documents/", registry.documents, name="marker_documents"),
    path("documents/review/", registry.review, name="marker_review"),
    path("documents/<int:pk>/file/", registry.download, name="marker_download"),
    path("session/", access.session, name="api_session"),
    path("overview/", views.api_overview, name="api_overview"),
    path("warehouse/", views.api_warehouse, name="api_warehouse"),
    path("solutions/", views.api_solutions, name="api_solutions"),
    path("dna-extraction/", views.api_dna_extraction, name="api_dna_extraction"),
    path("electrophoresis/", views.api_electrophoresis, name="api_electrophoresis"),
    path("samples/", views.api_samples, name="api_samples"),
    path("worklog/", views.api_worklog, name="api_worklog"),
    path("assays/", views.api_assays, name="api_assays"),
    path("assays/presets/", views.api_assays_presets, name="api_assays_presets"),
    path("assays/calc-ta/", views.api_assays_calc_ta, name="api_assays_calc_ta"),
    path("assays/calc-mix/", views.api_assays_calc_mix, name="api_assays_calc_mix"),
    path("equipment/", views.api_equipment, name="api_equipment"),
    path("natcenter/", views.api_natcenter, name="api_natcenter"),
    path("knowledge/", views.api_knowledge, name="api_knowledge"),
]
