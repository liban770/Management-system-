import hashlib
from datetime import timedelta

from django.contrib.auth.decorators import login_required
from django.db import connection
from django.db.models import Count
from django.http import JsonResponse
from django.shortcuts import render
from django.urls import path
from django.utils import timezone

from apps.accounts import roles as R
from apps.admissions.models import Applicant
from apps.affairs.models import AffairsCase
from apps.attendance.models import AttendanceRecord, AttendanceSession
from apps.audit.models import AuditEvent
from apps.examinations.models import GradeSheet
from apps.examinations.services import calculate_student_gpa
from apps.finance.services import calculate_student_balance, get_ledger_kpis
from apps.institutions.models import Faculty, Semester
from apps.registration.models import CourseRegistration
from apps.students.models import Student
from apps.timetable.models import ClassSession
from apps.verification.models import IssuedCredential

ADMIN_AUDIT = (R.SUPER_ADMIN, R.UNI_ADMIN)
WEEKDAYS = [
    (0, "MON", "Monday"),
    (1, "TUE", "Tuesday"),
    (2, "WED", "Wednesday"),
    (3, "THU", "Thursday"),
    (4, "FRI", "Friday"),
]


def _student_sessions_for_day(student, day_idx):
    return (
        ClassSession.objects.filter(
            offering__registrations__student=student,
            offering__registrations__status="registered",
            day_of_week=day_idx,
        )
        .select_related("offering", "offering__course", "offering__lecturer", "room")
        .order_by("start_time")
        .distinct()
    )


def _lecturer_sessions_for_day(user, day_idx):
    return (
        ClassSession.objects.filter(offering__lecturer=user, day_of_week=day_idx)
        .select_related("offering", "offering__course", "offering__semester", "room")
        .order_by("start_time")
    )


@login_required
def dashboard(request):
    u = request.user
    today = timezone.localdate()
    ctx = {"today": today, "semester": Semester.objects.filter(status__in=["open_registration", "active"]).first()}

    if u.has_role(R.STUDENT) and hasattr(u, "student_profile"):
        s = u.student_profile
        from apps.attendance.services import compute_rate

        regs = s.registrations.filter(status__in=["registered", "pending"]).select_related(
            "offering__course", "offering__semester"
        )
        day = today.weekday()
        sessions = _student_sessions_for_day(s, day)
        att = []
        for r in regs.filter(status="registered"):
            info = compute_rate(s, r.offering)
            att.append({"offering": r.offering, **info})
        gpa_data = calculate_student_gpa(s)
        balance_info = calculate_student_balance(s)
        open_cases = s.affairs_cases.exclude(status__in=[AffairsCase.Status.RESOLVED, AffairsCase.Status.CLOSED]).count()
        ctx.update(
            kind="student",
            student=s,
            regs=regs,
            today_sessions=sessions,
            attendance=att,
            credits=sum(r.offering.course.credit_hours for r in regs),
            gpa_data=gpa_data,
            balance_info=balance_info,
            open_cases=open_cases,
        )
        template = "dashboards/student.html"

    elif u.has_role(R.LECTURER) and not u.has_role(R.REGISTRAR, R.UNI_ADMIN, R.DEAN, R.HOD):
        day = today.weekday()
        offerings = u.taught_offerings.filter(
            semester__status__in=["open_registration", "active", "examination"]
        ).select_related("course", "semester")
        grade_sheets = GradeSheet.objects.filter(offering__in=offerings).select_related(
            "offering", "offering__course", "offering__semester"
        )
        ctx.update(
            kind="lecturer",
            offerings=offerings,
            today_sessions=_lecturer_sessions_for_day(u, day),
            open_sessions=AttendanceSession.objects.filter(offering__lecturer=u, status="open").select_related(
                "offering__course"
            ),
            grade_sheets=grade_sheets,
        )
        template = "dashboards/lecturer.html"

    else:
        by_faculty = list(Faculty.objects.annotate(n=Count("departments__programs__students")).values_list("code", "n"))
        status_counts = dict(Student.objects.values_list("enrollment_status").annotate(n=Count("id")))
        app_counts = dict(Applicant.objects.values_list("status").annotate(n=Count("id")))
        fin_kpis = get_ledger_kpis()
        active_affairs = AffairsCase.objects.exclude(
            status__in=[AffairsCase.Status.RESOLVED, AffairsCase.Status.CLOSED]
        ).count()
        verified_creds = IssuedCredential.objects.filter(status=IssuedCredential.Status.VERIFIED).count()
        pending_sheets = GradeSheet.objects.exclude(status=GradeSheet.Status.PUBLISHED).count()

        ctx.update(
            kind="staff",
            active_students=Student.objects.filter(enrollment_status__in=["enrolled", "active"]).count(),
            pending_admissions=Applicant.objects.filter(status__in=["submitted", "under_review", "info_required"]).count(),
            awaiting_enrollment=Applicant.objects.filter(status="accepted").count(),
            pending_registrations=CourseRegistration.objects.filter(status="pending").count(),
            programs=Student.objects.values("program").distinct().count(),
            active_affairs=active_affairs,
            verified_creds=verified_creds,
            pending_sheets=pending_sheets,
            fin_kpis=fin_kpis,
            can_students=u.has_role(R.REGISTRAR, R.UNI_ADMIN, R.DEAN, R.HOD, R.STUDENT_AFFAIRS, R.LECTURER),
            can_admissions=u.has_role(R.ADMISSIONS, R.REGISTRAR, R.UNI_ADMIN),
            can_finance=u.has_role(R.FINANCE, R.UNI_ADMIN, R.SUPER_ADMIN),
            can_affairs=u.has_role(R.STUDENT_AFFAIRS, R.UNI_ADMIN, R.DEAN, R.SUPER_ADMIN),
            can_verification=u.has_role(R.REGISTRAR, R.UNI_ADMIN, R.SUPER_ADMIN, R.DEAN, R.HOD),
            chart_faculty={"labels": [c for c, _ in by_faculty], "data": [n for _, n in by_faculty]},
            chart_status={"labels": [Student.Status(k).label for k in status_counts], "data": list(status_counts.values())},
            chart_apps={"labels": [Applicant.Status(k).label for k in app_counts], "data": list(app_counts.values())},
            recent_apps=Applicant.objects.select_related("desired_program").filter(
                status__in=["submitted", "under_review", "info_required", "accepted"]
            )[:6],
            events=AuditEvent.objects.all()[:6] if u.has_role(*ADMIN_AUDIT) else [],
        )
        template = "dashboards/staff.html"

    return render(request, template, ctx)


@login_required
def companion_home(request):
    """Mobile Companion Dashboard for Students & Lecturers (and quick mobile hub for staff)."""
    u = request.user
    today = timezone.localdate()
    day = today.weekday() if today.weekday() < 5 else 0
    semester = Semester.objects.filter(status__in=["open_registration", "active"]).first()

    if u.has_role(R.STUDENT) and hasattr(u, "student_profile"):
        s = u.student_profile
        from apps.attendance.services import compute_rate

        regs = list(
            s.registrations.filter(status__in=["registered", "pending"]).select_related(
                "offering", "offering__course", "offering__semester", "offering__lecturer"
            )
        )
        today_sessions = list(_student_sessions_for_day(s, day))
        if not today_sessions:
            # Fall back to next scheduled class in the week so hero card stays informative
            today_sessions = list(
                ClassSession.objects.filter(
                    offering__registrations__student=s,
                    offering__registrations__status="registered",
                )
                .select_related("offering", "offering__course", "offering__lecturer", "room")
                .order_by("day_of_week", "start_time")
                .distinct()[:3]
            )
        hero_session = today_sessions[0] if today_sessions else None
        gpa_data = calculate_student_gpa(s)
        balance_info = calculate_student_balance(s)
        recent_cases = list(s.affairs_cases.all()[:3])
        recent_notifs = list(u.notifications.order_by("-created_at")[:4])
        att = []
        for r in regs:
            if r.status == "registered":
                att.append({"offering": r.offering, **compute_rate(s, r.offering)})
        checkin_code = hashlib.sha256(f"{s.student_number}:{today.isoformat()}".encode("utf-8")).hexdigest()[:8].upper()

        return render(
            request,
            "companion/student_home.html",
            {
                "active_tab": "home",
                "page_label": "Home Overview",
                "semester": semester,
                "today": today,
                "student": s,
                "gpa_data": gpa_data,
                "balance_info": balance_info,
                "credits": sum(r.offering.course.credit_hours for r in regs),
                "regs": regs,
                "hero_session": hero_session,
                "today_sessions": today_sessions,
                "recent_cases": recent_cases,
                "recent_notifs": recent_notifs,
                "attendance": att,
                "checkin_code": checkin_code,
            },
        )

    # Lecturer / Academic Staff Mobile Teaching Workstation
    offerings = list(
        u.taught_offerings.filter(semester__status__in=["open_registration", "active", "examination"]).select_related(
            "course", "semester", "course__department"
        )
    )
    today_sessions = list(_lecturer_sessions_for_day(u, day))
    if not today_sessions and offerings:
        today_sessions = list(
            ClassSession.objects.filter(offering__in=offerings)
            .select_related("offering", "offering__course", "room")
            .order_by("day_of_week", "start_time")[:3]
        )
    hero_session = today_sessions[0] if today_sessions else None
    open_sessions = list(
        AttendanceSession.objects.filter(offering__lecturer=u, status="open").select_related("offering", "offering__course")
    )
    pending_sheets = list(
        GradeSheet.objects.filter(offering__in=offerings)
        .exclude(status=GradeSheet.Status.PUBLISHED)
        .select_related("offering", "offering__course")
    )
    pending_regs = (
        list(
            CourseRegistration.objects.filter(status="pending").select_related(
                "student", "student__user", "offering", "offering__course"
            )[:5]
        )
        if u.has_role(R.HOD, R.REGISTRAR, R.UNI_ADMIN, R.DEAN)
        else []
    )

    return render(
        request,
        "companion/lecturer_home.html",
        {
            "active_tab": "home",
            "page_label": "Teaching Workstation",
            "semester": semester,
            "today": today,
            "offerings": offerings,
            "hero_session": hero_session,
            "today_sessions": today_sessions,
            "open_sessions": open_sessions,
            "pending_sheets": pending_sheets,
            "pending_regs": pending_regs,
        },
    )


@login_required
def companion_schedule(request):
    """Mobile Academic Schedule & Live Session View."""
    u = request.user
    today = timezone.localdate()
    default_day = today.weekday() if today.weekday() < 5 else 0
    try:
        selected_day = int(request.GET.get("day", default_day))
        if selected_day not in (0, 1, 2, 3, 4):
            selected_day = default_day
    except (TypeError, ValueError):
        selected_day = default_day

    view_mode = request.GET.get("mode", "sessions")
    semester = Semester.objects.filter(status__in=["open_registration", "active"]).first()
    week_start = today - timedelta(days=today.weekday())
    days_bar = [
        {
            "idx": idx,
            "short": short,
            "full": full,
            "date": week_start + timedelta(days=idx),
            "is_today": (week_start + timedelta(days=idx)) == today,
            "is_selected": idx == selected_day,
        }
        for idx, short, full in WEEKDAYS
    ]

    is_student = u.has_role(R.STUDENT) and hasattr(u, "student_profile")
    if is_student:
        student = u.student_profile
        sessions = list(_student_sessions_for_day(student, selected_day))
        all_week_counts = {
            idx: _student_sessions_for_day(student, idx).count() for idx, _, _ in WEEKDAYS
        }
        upcoming_assessments = (
            GradeSheet.objects.filter(offering__registrations__student=student, offering__registrations__status="registered")
            .select_related("offering", "offering__course", "offering__semester")
            .distinct()
        )
        recent_attendance = (
            AttendanceRecord.objects.filter(student=student)
            .select_related("session", "session__offering__course")
            .order_by("-session__session_date")
            .first()
        )
    else:
        sessions = list(_lecturer_sessions_for_day(u, selected_day))
        if not sessions and u.has_role(R.REGISTRAR, R.UNI_ADMIN, R.SUPER_ADMIN, R.DEAN, R.HOD):
            sessions = list(
                ClassSession.objects.filter(day_of_week=selected_day)
                .select_related("offering", "offering__course", "offering__lecturer", "room")
                .order_by("start_time")[:12]
            )
        all_week_counts = {
            idx: (
                _lecturer_sessions_for_day(u, idx).count()
                if u.taught_offerings.exists()
                else ClassSession.objects.filter(day_of_week=idx).count()
            )
            for idx, _, _ in WEEKDAYS
        }
        upcoming_assessments = GradeSheet.objects.filter(offering__lecturer=u).select_related(
            "offering", "offering__course", "offering__semester"
        )
        recent_attendance = None

    for d in days_bar:
        d["count"] = all_week_counts.get(d["idx"], 0)

    featured_session = sessions[0] if sessions else None

    return render(
        request,
        "companion/schedule.html",
        {
            "active_tab": "schedule",
            "page_label": "Academic Schedule",
            "semester": semester,
            "today": today,
            "days_bar": days_bar,
            "selected_day": selected_day,
            "selected_day_name": WEEKDAYS[selected_day][2],
            "view_mode": view_mode,
            "sessions": sessions,
            "featured_session": featured_session,
            "upcoming_assessments": upcoming_assessments,
            "recent_attendance": recent_attendance,
            "is_student": is_student,
        },
    )


def health(request):
    """Lightweight liveness/readiness probe verifying database connectivity."""
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
        return JsonResponse({"status": "ok", "service": "universityos", "database": "connected"})
    except Exception:
        return JsonResponse({"status": "error", "service": "universityos", "database": "unavailable"}, status=503)


def permission_denied(request, exception=None):
    return render(request, "errors/403.html", status=403)


def page_not_found(request, exception=None):
    return render(request, "errors/404.html", status=404)


def server_error(request):
    return render(request, "errors/500.html", status=500)


app_name = "core"
urlpatterns = [
    path("", dashboard, name="dashboard"),
    path("health/", health, name="health"),
    path("companion/", companion_home, name="companion_home"),
    path("companion/schedule/", companion_schedule, name="companion_schedule"),
]
