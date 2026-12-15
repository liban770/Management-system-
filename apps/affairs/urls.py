from django.urls import path
from . import views

app_name = "affairs"

urlpatterns = [
    path("", views.case_ledger_view, name="ledger"),
    path("export/", views.export_cases_csv, name="export_csv"),
    path("create/", views.case_create_view, name="case_create"),
    path("case/<int:pk>/", views.case_dossier_view, name="case_dossier"),
    path("my-cases/", views.my_cases_view, name="my_cases"),
]
