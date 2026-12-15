from django.urls import path
from . import views

app_name = "finance"

urlpatterns = [
    path("", views.ledger_view, name="ledger"),
    path("export/", views.export_ledger_csv, name="export_csv"),
    path("invoice/create/", views.invoice_create, name="invoice_create"),
    path("invoice/<int:pk>/", views.invoice_detail, name="invoice_detail"),
    path("batch-bill/", views.batch_bill_view, name="batch_bill"),
    path("statement/<int:student_id>/", views.student_statement_view, name="student_statement"),
    path("my-statement/", views.my_statement, name="my_statement"),
    path("payment/record/<int:student_id>/", views.record_payment_view, name="record_payment"),
    path("hold/toggle/<int:student_id>/", views.toggle_hold_view, name="toggle_hold"),
]
