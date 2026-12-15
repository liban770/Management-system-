from django.urls import path
from . import views

app_name = "verification"

urlpatterns = [
    path("", views.registry_ledger_view, name="ledger"),
    path("public/", views.public_verify_portal, name="public_portal"),
    path("issue/", views.issue_credential_view, name="issue"),
    path("export/", views.export_verification_csv, name="export_csv"),
    path("credential/<int:pk>/revoke/", views.revoke_credential_view, name="revoke"),
    path("receipt/<str:serial_number>.json", views.credential_receipt_json, name="receipt_json"),
]
