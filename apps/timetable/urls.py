from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import path

from apps.academics.models import CourseOffering
from apps.accounts import roles as R
from apps.accounts.scopes import scoped_department_ids
from apps.audit import services as audit
from apps.core.crud import Crud, crud_urls
from apps.core.forms import StyledModelForm
from apps.core.permissions import require_roles
from apps.notifications.services import notify
from apps.registration.models import CourseRegistration

from .models import ClassSession, Room, TimetableChange
from .services import find_conflicts

MANAGE = (R.UNI_ADMIN, R.REGISTRAR, R.HOD)


class RoomForm(StyledModelForm):
    class Meta:
        model = Room
        fields = ["name", "building", "campus", "capacity", "status"]


class SessionForm(StyledModelForm):
    class Meta:
        model = ClassSession
        fields = ["offering", "day_of_week", "room", "start_time", "end_time", "effective_from", "effective_until"]

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.fields["offering"].queryset = CourseOffering.objects.exclude(status="cancelled").select_related("course", "semester")
        self.fields["room"].queryset = Room.objects.filter(status="active")

    def clean(self):
        data = super().clean()
        o, room = data.get("offering"), data.get("room")
        user = getattr(self, "user", None)
        if o and user is not None:
            ids = scoped_department_ids(user)
            if ids is not None and o.course.department_id not in ids:
                raise forms.ValidationError("You can only schedule offerings in your own department(s).")
        if o and room and data.get("start_time") and data.get("end_time"):
            errs = find_conflicts(o, data["day_of_week"], data["start_time"], data["end_time"], room,
                                  data.get("effective_from"), data.get("effective_until"), exclude_pk=self.instance.pk)
            if errs:
                raise forms.ValidationError(errs)
        return data

    def save(self, commit=True):
        created = self.instance.pk is None
        session = super().save(commit)
        if commit:
            notify_change(session, getattr(self, "user", None), f"{'Scheduled' if created else 'Updated'}: {session}")
        return session


CRUDS = [
    Crud("room", Room, RoomForm, "Rooms", "Room", app="timetable", manage_roles=(R.UNI_ADMIN, R.REGISTRAR),
         view_roles=(R.UNI_ADMIN, R.REGISTRAR, R.HOD, R.DEAN),
         columns=[("Room", "name"), ("Building", "building"), ("Campus", "campus"), ("Capacity", "capacity"), ("Status", "status", "badge")],
         search=("name", "building")),
    Crud("session", ClassSession, SessionForm, "Class Sessions", "Class session", app="timetable", manage_roles=MANAGE,
         view_roles=MANAGE + (R.DEAN,),
         columns=[("Course", "offering.course"), ("Group", "offering.class_group"), ("Day", "day_of_week", "text"),
                  ("Start", "start_time"), ("End", "end_time"), ("Room", "room"), ("Lecturer", "offering.lecturer")],
         search=("offering__course__code",), filters=("day_of_week", "room"),
         select_related=("offering__course", "offering__lecturer", "room")),
]


def _day_name(obj):
    return obj.get_day_of_week_display()


CRUDS[1].columns[2] = ("Day", _day_name)


def _scope_sessions(user, request):
    """Which sessions this user may view, and the label for the view."""
    qs = ClassSession.objects.select_related("offering__course", "offering__lecturer", "offering__semester", "room")
    view = request.GET.get("view", "mine")
    if view == "mine":
        parts = []
        if hasattr(user, "student_profile"):
            return qs.filter(offering__registrations__student=user.student_profile,
                             offering__registrations__status="registered").distinct(), "My timetable"
        return qs.filter(offering__lecturer=user), "My timetable"
    if view == "room" and request.GET.get("room"):
        return qs.filter(room_id=request.GET["room"]), "Room timetable"
    if view == "department" and request.GET.get("department"):
        ids = scoped_department_ids(user)
        did = int(request.GET["department"])
        if ids is not None and did not in ids:
            raise PermissionDenied
        return qs.filter(offering__course__department_id=did), "Department timetable"
    if view == "all":
        if not user.has_role(R.UNI_ADMIN, R.REGISTRAR, R.DEAN, R.HOD, R.STUDENT_AFFAIRS, R.LECTURER, R.STUDENT):
            raise PermissionDenied
        return qs, "University-wide schedule"
    return qs.none(), "My timetable"


@login_required
def timetable_view(request):
    from apps.institutions.models import Department
    sessions, label = _scope_sessions(request.user, request)
    sessions = sessions.exclude(offering__status="cancelled")
    sem = request.GET.get("semester")
    if sem:
        sessions = sessions.filter(offering__semester_id=sem)
    else:
        sessions = sessions.filter(offering__semester__status__in=["open_registration", "active", "examination"])
    days = []
    for num, name in ClassSession.DAYS:
        day_sessions = [s for s in sessions if s.day_of_week == num]
        if day_sessions or num < 5:
            days.append({"num": num, "name": name, "sessions": day_sessions})
    from django.utils import timezone
    return render(request, "timetable/view.html", {
        "days": days, "label": label, "view": request.GET.get("view", "mine"), "today": timezone.localdate().weekday(),
        "rooms": Room.objects.all(), "departments": Department.objects.all(), "f": request.GET,
        "can_manage": request.user.has_role(*MANAGE),
    })


def notify_change(session, by, description):
    TimetableChange.objects.create(session=session, offering=session.offering, description=description[:300], changed_by=by)
    audit.log("timetable.change", session, actor=by, reason=description)
    users = {r.student.user for r in CourseRegistration.objects.filter(offering=session.offering, status="registered").select_related("student__user")}
    if session.offering.lecturer:
        users.add(session.offering.lecturer)
    for u in users:
        if u != by:
            notify(u, f"Timetable change: {session.offering.course.code}", body=description[:300], url="/timetable/")


app_name = "timetable"
urlpatterns = [path("", timetable_view, name="view")]
for _c in CRUDS:
    urlpatterns += crud_urls(_c)
