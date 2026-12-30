from django.urls import include, path
from . import enrollment, passports, preparation, timeline

urlpatterns = [
    path("", passports.registry, name="passport_index"),
    path("options/", enrollment.options, name="passport_options"),
    path("enroll/", enrollment.enroll, name="passport_enroll"),
    path("batch/<int:batch_id>/", passports.intake, name="passport_batch"),
    path("batch/<int:batch_id>/candidates/", enrollment.candidates, name="passport_candidates"),
    path("sample/<int:sample_id>/", passports.detail, name="passport_detail"),
    path("sample/<int:sample_id>/preparation/", preparation.update, name="passport_preparation"),
    path("sample/<int:sample_id>/history/", timeline.history, name="passport_history"),
    path("sample/<int:sample_id>/project/", enrollment.attach_project, name="passport_project"),
    path("sample/<int:sample_id>/records/", include("samples.records")),
    path("sample/<int:sample_id>/custody/", include("samples.custody")),
    path("sample/<int:sample_id>/expenses/", include("samples.expenses")),
]
