from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import path
from django.utils import timezone

from apps.accounts import roles as R
from apps.audit import services as audit
from apps.core.permissions import require_roles

from .forms import ApplicantForm, ReviewForm, StatusLookupForm, TransitionForm
from .models import Applicant, ApplicationHistory
from .services import enroll, transition

STAFF = (R.ADMISSIONS, R.REGISTRAR, R.UNI_ADMIN)
ENROLLERS = (R.REGISTRAR, R.UNI_ADMIN)


@login_required
def applicant_list(request):
    require_roles(request.user, *STAFF)
    qs = Applicant.objects.select_related("desired_program", "intake", "assigned_reviewer")
    q, st = request.GET.get("q", "").strip(), request.GET.get("status", "")
    if q:
        qs = qs.filter(Q(full_name__icontains=q) | Q(application_number__icontains=q) | Q(email__icontains=q))
    if st:
        qs = qs.filter(status=st)
    counts = {s: Applicant.objects.filter(status=s).count() for s, _ in Applicant.Status.choices}
    page = Paginator(qs, 20).get_page(request.GET.get("page"))
    return render(request, "admissions/list.html", {"page": page, "q": q, "status": st, "statuses": Applicant.Status.choices,
                                                     "counts": counts})


@login_required
def applicant_create(request):
    require_roles(request.user, *STAFF)
    form = ApplicantForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        a = form.save(commit=False)
        a.status, a.submitted_at = Applicant.Status.SUBMITTED, timezone.now()
        a.save()
        ApplicationHistory.objects.create(applicant=a, to_status="submitted", reason="Entered by staff", changed_by=request.user)
        audit.log("admission.create", a, new=audit.snapshot(a))
        messages.success(request, f"Application {a.application_number} created.")
        return redirect("admissions:detail", pk=a.pk)
    return render(request, "core/crud_form.html", {"form": form, "object": None, "back_url": "/admissions/",
                                                    "cfg": type("c", (), {"singular": "Application", "title": "Admissions"})})


@login_required
def applicant_detail(request, pk):
    require_roles(request.user, *STAFF)
    a = get_object_or_404(Applicant.objects.select_related("desired_program", "intake", "decided_by", "assigned_reviewer"), pk=pk)
    tform = TransitionForm(a, request.POST or None) if a.allowed_next else None
    rform = ReviewForm(instance=a)
    if request.method == "POST":
        if "review" in request.POST:
            old = audit.snapshot(a)
            rform = ReviewForm(request.POST, instance=a)
            if rform.is_valid():
                rform.save()
                audit.log("admission.review", a, old=old, new=audit.snapshot(a))
                messages.success(request, "Review saved.")
                return redirect("admissions:detail", pk=pk)
        elif "transition" in request.POST and tform is not None and tform.is_valid():
            try:
                transition(a, tform.cleaned_data["to"], request.user, tform.cleaned_data["reason"])
                messages.success(request, "Status updated.")
                return redirect("admissions:detail", pk=pk)
            except ValidationError as e:
                tform.add_error(None, e)
        elif "enroll" in request.POST:
            require_roles(request.user, *ENROLLERS)
            try:
                s = enroll(a, request.user)
                messages.success(request, f"Enrolled as student {s.student_number}. The student can set a password via Forgot password.")
                return redirect("students:detail", pk=s.pk)
            except ValidationError as e:
                messages.error(request, "; ".join(e.messages))
    return render(request, "admissions/detail.html", {
        "a": a, "tform": tform, "rform": rform, "history": a.history.select_related("changed_by"),
        "can_enroll": a.status == "accepted" and request.user.has_role(*ENROLLERS),
    })


# ---- public applicant portal (no login) ----------------------------------------------------------
def apply(request):
    form = ApplicantForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        a = form.save(commit=False)
        a.status, a.submitted_at = Applicant.Status.SUBMITTED, timezone.now()
        a.save()
        ApplicationHistory.objects.create(applicant=a, to_status="submitted", reason="Submitted online")
        audit.log("admission.apply", a, actor=None, new={"program": a.desired_program.code})
        return render(request, "admissions/apply_done.html", {"a": a})
    return render(request, "admissions/apply.html", {"form": form})


def track(request):
    form = StatusLookupForm(request.POST or None)
    result = None
    if request.method == "POST" and form.is_valid():
        result = Applicant.objects.filter(application_number=form.cleaned_data["application_number"].strip(),
                                          email__iexact=form.cleaned_data["email"]).first()
        if result is None:
            form.add_error(None, "No application matches those details.")
    return render(request, "admissions/track.html", {"form": form, "result": result})


app_name = "admissions"
urlpatterns = [
    path("", applicant_list, name="list"),
    path("new/", applicant_create, name="create"),
    path("<int:pk>/", applicant_detail, name="detail"),
    path("apply/", apply, name="apply"),
    path("track/", track, name="track"),
]
