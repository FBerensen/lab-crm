from django.urls import path
from natcenter import personal, registration, statistics, tracking, work_totals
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
    path("natcenter/samples/", tracking.samples, name="natcenter_samples"),
    path("natcenter/import/", registration.upload, name="natcenter_import"),
    path("natcenter/template/", tracking.template, name="natcenter_template"),
    path("natcenter/stage/", tracking.mark_stage, name="natcenter_stage"),
    path("natcenter/summary-work/", work_totals.journal, name="natcenter_totals"),
    path("natcenter/stats/", statistics.summary, name="natcenter_stats"),
    path("natcenter/team/", tracking.team, name="natcenter_team"),
    path("natcenter/personal/", personal.my_marks, name="natcenter_personal"),
    path("natcenter/lookup/", registration.lookup, name="natcenter_lookup"),
    path("natcenter/verify/", registration.verify, name="natcenter_verify"),
    path("natcenter/history/", tracking.history, name="natcenter_history"),
    path("natcenter/", views.api_natcenter, name="api_natcenter"),
    path("knowledge/", views.api_knowledge, name="api_knowledge"),
]
