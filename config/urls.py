from django.contrib import admin
from django.urls import include, path

handler403 = "apps.core.urls.permission_denied"
handler404 = "apps.core.urls.page_not_found"
handler500 = "apps.core.urls.server_error"

urlpatterns = [
    path("django-admin/", admin.site.urls),
    path("", include("apps.core.urls")),
    path("accounts/", include("apps.accounts.urls")),
    path("institution/", include("apps.institutions.urls")),
    path("admissions/", include("apps.admissions.urls")),
    path("students/", include("apps.students.urls")),
    path("academics/", include("apps.academics.urls")),
    path("registration/", include("apps.registration.urls")),
    path("timetable/", include("apps.timetable.urls")),
    path("attendance/", include("apps.attendance.urls")),
    path("notifications/", include("apps.notifications.urls")),
    path("examinations/", include("apps.examinations.urls")),
    path("finance/", include("apps.finance.urls")),
    path("affairs/", include("apps.affairs.urls")),
    path("verification/", include("apps.verification.urls")),
    path("audit/", include("apps.audit.urls")),
]
