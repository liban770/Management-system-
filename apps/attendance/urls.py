import csv

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import path
from django.utils import timezone

from apps.academics.models import CourseOffering
from apps.accounts import roles as R
from apps.accounts.scopes import scoped_department_ids
from apps.audit import services as audit
from apps.core.forms import StyledModelForm
from apps.core.permissions import require_roles
from apps.registration.models import CourseRegistration
from apps.students.models import Student

from .models import AttendanceCorrection, AttendanceRecord, AttendanceSession
from .services import compute_rate, warn_if_low

OVERSIGHT = (R.HOD, R.DEAN, R.REGISTRAR, R.STUDENT_AFFAIRS, R.UNI_ADMIN)
CORRECTORS = (R.HOD, R.REGISTRAR, R.UNI_ADMIN)


class SessionForm(StyledModelForm):
    class Meta:
        model = AttendanceSession
        fields = ["session_date", "start_time", "remarks"]


def _can_view(user, offering):
    if offering.lecturer_id == user.id:
        return True
    if user.has_role(*OVERSIGHT):
        ids = scoped_department_ids(user)
        return ids is None or offering.course.department_id in ids
    return False


def _get_offering(request, pk):
    o = get_object_or_404(CourseOffering.objects.select_related("course__department", "semester", "lecturer"), pk=pk)
    if not _can_view(request.user, o):
        raise PermissionDenied
    return o


def _roster(offering):
    return Student.objects.filter(registrations__offering=offering, registrations__status="registered").select_related("user").distinct().order_by("student_number")


@login_required
def home(request):
    user = request.user
    current = ["open_registration", "active", "examination"]
    if user.has_role(R.STUDENT) and hasattr(user, "student_profile"):
        s = user.student_profile
        rows = []
        for reg in s.registrations.filter(status="registered", offering__semester__status__in=current).select_related("offering__course", "offering__semester"):
            info = compute_rate(s, reg.offering)
            recs = (AttendanceRecord.objects.filter(student=s, session__offering=reg.offering)
                    .select_related("session").order_by("-session__session_date")[:8])
            rows.append({"offering": reg.offering, "info": info, "recent": recs})
        return render(request, "attendance/student.html", {"rows": rows})
    require_roles(user, R.LECTURER, *OVERSIGHT)
    qs = CourseOffering.objects.filter(semester__status__in=current).select_related("course__department", "semester", "lecturer")
    ids = scoped_department_ids(user)
    if user.has_role(R.LECTURER) and not user.has_role(*OVERSIGHT):
        qs = qs.filter(lecturer=user)
    elif ids is not None:
        qs = qs.filter(course__department_id__in=ids)
    rows = []
    for o in qs:
        total = o.attendance_sessions.count()
        closed = o.attendance_sessions.filter(status="closed").count()
        rows.append({"o": o, "total": total, "open": total - closed})
    return render(request, "attendance/home.html", {"rows": rows})


@login_required
def offering_view(request, pk):
    o = _get_offering(request, pk)
    is_lecturer = o.lecturer_id == request.user.id
    form = SessionForm(request.POST or None, initial={"session_date": timezone.localdate()})
    if request.method == "POST":
        if not is_lecturer:
            raise PermissionDenied
        if form.is_valid():
            s = form.save(commit=False)
            s.offering, s.created_by = o, request.user
            if AttendanceSession.objects.filter(offering=o, session_date=s.session_date, start_time=s.start_time).exists():
                form.add_error(None, "A session already exists for that date and time.")
            else:
                s.save()
                audit.log("attendance.session_create", s)
                return redirect("attendance:session", pk=s.pk)
    roster = _roster(o)
    report = [{"student": st, **compute_rate(st, o)} for st in roster]
    return render(request, "attendance/offering.html", {
        "o": o, "sessions": o.attendance_sessions.all(), "form": form, "is_lecturer": is_lecturer, "report": report,
    })


@login_required
def offering_export(request, pk):
    o = _get_offering(request, pk)
    audit.log("export.attendance", o)
    resp = HttpResponse(content_type="text/csv")
    resp["Content-Disposition"] = f'attachment; filename="attendance_{o.course.code}.csv"'
    w = csv.writer(resp)
    w.writerow(["Student number", "Name", "Present", "Late", "Excused", "Absent", "Rate %", "Below threshold"])
    for st in _roster(o):
        i = compute_rate(st, o)
        c = i["counts"]
        w.writerow([st.student_number, st.user.full_name, c["present"], c["late"], c["excused"], c["absent"], i["rate"] if i["rate"] is not None else "", "yes" if i["below"] else "no"])
    return resp


@login_required
def session_view(request, pk):
    s = get_object_or_404(AttendanceSession.objects.select_related("offering__course__department", "offering__lecturer", "offering__semester"), pk=pk)
    o = s.offering
    if not _can_view(request.user, o):
        raise PermissionDenied
    is_lecturer = o.lecturer_id == request.user.id
    editable = is_lecturer and s.status == "open"
    roster = list(_roster(o))
    existing = {r.student_id: r for r in s.records.select_related("student")}
    if request.method == "POST":
        if "save" in request.POST or "close" in request.POST:
            if not editable:
                raise PermissionDenied
            valid = {c for c, _ in AttendanceRecord.Status.choices}
            with transaction.atomic():
                for st in roster:
                    status = request.POST.get(f"status_{st.pk}")
                    if status in valid:
                        AttendanceRecord.objects.update_or_create(
                            session=s, student=st, defaults={"status": status, "remarks": request.POST.get(f"remarks_{st.pk}", "")[:300], "recorded_by": request.user})
                if "close" in request.POST:
                    missing = [st for st in roster if not AttendanceRecord.objects.filter(session=s, student=st).exists()]
                    if missing:
                        messages.error(request, f"Mark all students before closing ({len(missing)} unmarked).")
                        return redirect("attendance:session", pk=pk)
                    s.status = "closed"
                    s.save(update_fields=["status"])
                    audit.log("attendance.session_close", s)
            if "close" in request.POST:
                for st in roster:
                    warn_if_low(st, o)
            messages.success(request, "Attendance saved." if "save" in request.POST else "Session closed.")
            return redirect("attendance:session", pk=pk)
        if "correct" in request.POST:
            if not (is_lecturer or request.user.has_role(*CORRECTORS)):
                raise PermissionDenied
            rec = get_object_or_404(AttendanceRecord, pk=request.POST.get("record"), session=s)
            new = request.POST.get("new_status")
            reason = request.POST.get("reason", "").strip()
            if s.status != "closed":
                messages.error(request, "Only closed sessions need corrections; edit the roster directly.")
            elif new not in dict(AttendanceRecord.Status.choices) or new == rec.status:
                messages.error(request, "Choose a different valid status.")
            elif not reason:
                messages.error(request, "A reason is required for corrections.")
            else:
                with transaction.atomic():
                    AttendanceCorrection.objects.create(record=rec, old_status=rec.status, new_status=new, reason=reason, corrected_by=request.user)
                    audit.log("attendance.correction", rec, old={"status": rec.status}, new={"status": new}, reason=reason)
                    rec.status = new
                    rec.save(update_fields=["status", "updated_at"])
                warn_if_low(rec.student, o)
                messages.success(request, "Correction recorded; the original value is preserved in history.")
            return redirect("attendance:session", pk=pk)
    rows = [{"student": st, "record": existing.get(st.pk)} for st in roster]
    corrections = AttendanceCorrection.objects.filter(record__session=s).select_related("record__student__user", "corrected_by")
    return render(request, "attendance/session.html", {
        "s": s, "o": o, "rows": rows, "editable": editable, "statuses": AttendanceRecord.Status.choices,
        "can_correct": s.status == "closed" and (is_lecturer or request.user.has_role(*CORRECTORS)), "corrections": corrections,
    })


app_name = "attendance"
urlpatterns = [
    path("", home, name="home"),
    path("offering/<int:pk>/", offering_view, name="offering"),
    path("offering/<int:pk>/export/", offering_export, name="export"),
    path("session/<int:pk>/", session_view, name="session"),
]
