from django.urls import path
from . import views

app_name = "examinations"

urlpatterns = [
    path("", views.grade_sheet_list, name="list"),
    path("sheet/<int:pk>/", views.grade_sheet_detail, name="sheet_detail"),
    path("my-results/", views.my_results, name="my_results"),
    path("transcript/", views.official_transcript, name="transcript_default"),
    path("transcript/<int:student_id>/", views.official_transcript, name="transcript_view"),
    path("amendments/", views.grade_amendment_list, name="amendment_list"),
    path("amendments/request/<int:grade_id>/", views.grade_amendment_request, name="amendment_request"),
]
