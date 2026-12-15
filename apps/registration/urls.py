from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import path

from apps.academics.models import CourseOffering
from apps.accounts import roles as R
from apps.accounts.scopes import scoped_department_ids
from apps.core.forms import StyledForm
from apps.core.permissions import require_roles
from apps.institutions.models import InstitutionProfile
from apps.students.models import Student

from . import services
from .models import CourseRegistration

STAFF = (R.REGISTRAR, R.UNI_ADMIN, R.HOD, R.DEAN)
MANUAL = (R.REGISTRAR, R.UNI_ADMIN)


class ManualForm(StyledForm):
    student_number = forms.CharField()
    offering = forms.ModelChoiceField(queryset=CourseOffering.objects.none())
    override_prereq = forms.BooleanField(required=False, label="Override prerequisites")
    override_capacity = forms.BooleanField(required=False, label="Override capacity")
    reason = forms.CharField(widget=forms.Textarea, required=False, help_text="Required when recording an exception.")

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.fields["offering"].queryset = CourseOffering.objects.filter(status="open").select_related("course", "semester")

    def clean_student_number(self):
        n = self.cleaned_data["student_number"].strip()
        try:
            return Student.objects.get(student_number=n)
        except Student.DoesNotExist:
            raise forms.ValidationError("No student with that number.")


def _student(user):
    return getattr(user, "student_profile", None)


def _visible_regs(user):
    qs = CourseRegistration.objects.select_related("student__user", "offering__course", "offering__semester")
    ids = scoped_department_ids(user)
    return qs if ids is None else qs.filter(offering__course__department_id__in=ids)


@login_required
def home(request):
    student = _student(request.user)
    if student and request.user.has_role(R.STUDENT):
        offerings = (CourseOffering.objects.filter(status="open", semester__status__in=["open_registration", "active"])
                     .select_related("course__department", "semester", "lecturer").prefetch_related("sessions"))
        mine_ids = set(student.registrations.filter(status__in=CourseRegistration.ACTIVE_STATES).values_list("offering_id", flat=True))
        rows = []
        for o in offerings:
            errs = [] if o.pk in mine_ids else services.validate(student, o)
            rows.append({"o": o, "errors": [m for _, m in errs], "registered": o.pk in mine_ids,
                         "seats": services.seats_taken(o)})
        regs = student.registrations.select_related("offering__course", "offering__semester", "offering__lecturer")
        active = [r for r in regs if r.status in CourseRegistration.ACTIVE_STATES]
        return render(request, "registration/student_home.html", {
            "student": student, "rows": rows, "regs": regs, "load": sum(r.offering.course.credit_hours for r in active),
            "max_load": InstitutionProfile.get().max_credit_load,
        })
    require_roles(request.user, *STAFF)
    all_regs = _visible_regs(request.user)
    pending = [r for r in all_regs.filter(status="pending") if services.can_approve(request.user, r)]
    status = request.GET.get("status", "")
    q = request.GET.get("q", "").strip()
    regs = all_regs
    if status:
        regs = regs.filter(status=status)
    if q:
        regs = regs.filter(student__student_number__icontains=q) | regs.filter(offering__course__code__icontains=q)
    page = Paginator(regs, 20).get_page(request.GET.get("page"))
    return render(request, "registration/staff_home.html", {
        "pending": pending, "page": page, "q": q, "status": status, "statuses": CourseRegistration.Status.choices,
        "can_manual": request.user.has_role(*MANUAL), "manual": ManualForm() if request.user.has_role(*MANUAL) else None,
    })


@login_required
def register_self(request, offering_id):
    student = _student(request.user)
    if request.method != "POST" or not student or not request.user.has_role(R.STUDENT):
        raise PermissionDenied
    offering = get_object_or_404(CourseOffering, pk=offering_id)
    try:
        reg = services.register(student, offering, request.user)
        messages.success(request, f"{offering.course.code}: " + ("submitted for approval." if reg.status == "pending" else "registered."))
    except ValidationError as e:
        messages.error(request, " ".join(e.messages))
    return redirect("registration:home")


@login_required
def drop_view(request, pk):
    reg = get_object_or_404(CourseRegistration.objects.select_related("student", "offering__semester"), pk=pk)
    if request.method != "POST":
        raise PermissionDenied
    own = reg.student.user_id == request.user.id and request.user.has_role(R.STUDENT)
    staff = request.user.has_role(*MANUAL)
    if not (own or staff):
        raise PermissionDenied
    try:
        services.drop(reg, request.user, request.POST.get("reason", ""), staff=staff and not own)
        messages.success(request, "Course dropped. The record is kept in your history.")
    except ValidationError as e:
        messages.error(request, " ".join(e.messages))
    return redirect("registration:home")


@login_required
def decide_view(request, pk):
    reg = get_object_or_404(CourseRegistration, pk=pk)
    if request.method != "POST":
        raise PermissionDenied
    try:
        services.decide(reg, request.user, request.POST.get("decision") == "approve", request.POST.get("reason", ""))
        messages.success(request, "Decision recorded.")
    except ValidationError as e:
        messages.error(request, " ".join(e.messages))
    return redirect("registration:home")


@login_required
def manual_register(request):
    require_roles(request.user, *MANUAL)
    form = ManualForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        overrides = [k for k, flag in (("prereq", d["override_prereq"]), ("capacity", d["override_capacity"])) if flag]
        try:
            services.register(d["student_number"], d["offering"], request.user, overrides, d["reason"])
            messages.success(request, "Registration recorded.")
        except ValidationError as e:
            messages.error(request, " ".join(e.messages))
    elif request.method == "POST":
        messages.error(request, "; ".join(f"{k}: {' '.join(v)}" for k, v in form.errors.items()))
    return redirect("registration:home")


@login_required
def summary(request):
    student = _student(request.user)
    if not student:
        raise PermissionDenied
    regs = [r for r in student.registrations.select_related("offering__course", "offering__semester", "offering__lecturer")
            if r.status in CourseRegistration.ACTIVE_STATES]
    return render(request, "registration/summary.html", {"student": student, "regs": regs,
                                                          "total": sum(r.offering.course.credit_hours for r in regs)})


app_name = "registration"
urlpatterns = [
    path("", home, name="home"),
    path("register/<int:offering_id>/", register_self, name="register"),
    path("drop/<int:pk>/", drop_view, name="drop"),
    path("decide/<int:pk>/", decide_view, name="decide"),
    path("manual/", manual_register, name="manual"),
    path("summary/", summary, name="summary"),
]
