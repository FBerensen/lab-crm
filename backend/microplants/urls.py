from django.urls import path

from . import views

urlpatterns = [
    path("", views.cards, name="microplant_cards"),
    path("<uuid:token>/", views.card_detail, name="microplant_card"),
    path("batches/", views.batches, name="microplant_batches"),
    path("batches/<int:pk>/", views.batch_detail, name="microplant_batch"),
    path("options/", views.options, name="microplant_options"),
    path("movements/", views.movements, name="microplant_movements"),
    path("costs/", views.costs, name="microplant_costs"),
]
