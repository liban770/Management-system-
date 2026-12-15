import csv
from decimal import Decimal
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Q
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from apps.accounts import roles as R
from apps.audit import services as audit
from apps.students.models import Student

from .forms import CaseCreateForm, CaseNoteForm, CaseUpdateForm
from .models import AffairsCase, CaseNote
from .services import add_case_note, create_case, get_affairs_kpis, update_case_status

AFFAIRS_STAFF = (R.STUDENT_AFFAIRS, R.UNI_ADMIN, R.SUPER_ADMIN, R.DEAN)


def require_affairs_staff(user):
    if not user.has_role(*AFFAIRS_STAFF):
        raise PermissionDenied("Access restricted to Student Affairs and Dean Directorate officers.")


@login_required
def case_ledger_view(request):
    """Unified campus welfare triage, disciplinary review, and student service desk ledger."""
    user = request.user
    if user.has_role(R.STUDENT) and not user.has_role(*R.STAFF_ROLES):
        return redirect("affairs:my_cases")

    require_affairs_staff(user)

    cases = AffairsCase.objects.select_related("student", "student__user", "student__program", "assigned_to").all()

    # Queue Category Filter
    queue = request.GET.get("queue")
    if queue == "resolved":
        cases = cases.filter(status__in=[AffairsCase.Status.RESOLVED, AffairsCase.Status.CLOSED])
    elif queue and queue in dict(AffairsCase.Category.choices):
        cases = cases.filter(category=queue).exclude(status__in=[AffairsCase.Status.RESOLVED, AffairsCase.Status.CLOSED])
    else:
        # Default: All active tickets
        cases = cases.exclude(status__in=[AffairsCase.Status.RESOLVED, AffairsCase.Status.CLOSED])

    # Priority Filter
    priority = request.GET.get("priority")
    if priority:
        cases = cases.filter(priority=priority)

    # Search Query
    q = request.GET.get("q", "").strip()
    if q:
        cases = cases.filter(
            Q(case_number__icontains=q) |
            Q(subject__icontains=q) |
            Q(student__student_number__icontains=q) |
            Q(student__user__first_name__icontains=q) |
            Q(student__user__last_name__icontains=q)
        )

    kpis = get_affairs_kpis()

    return render(request, "affairs/ledger.html", {
        "cases": cases,
        "total_count": cases.count(),
        "selected_queue": queue or "all",
        "selected_priority": priority,
        "query": q,
        "kpis": kpis,
        "category_choices": AffairsCase.Category.choices,
        "priority_choices": AffairsCase.Priority.choices,
    })


@login_required
def case_dossier_view(request, pk):
    """Comprehensive Student Welfare Incident Case Dossier matching design mockup."""
    case = get_object_or_404(
        AffairsCase.objects.select_related(
            "student", "student__user", "student__program", "student__program__department", "assigned_to", "created_by"
        ),
        pk=pk
    )
    user = request.user

    # Permission check: Student can view own; staff can view all
    is_staff = user.has_role(*AFFAIRS_STAFF)
    student_profile = getattr(user, "student_profile", None)
    is_owner = (student_profile is not None and student_profile.pk == case.student_id)

    if not (is_staff or is_owner):
        raise PermissionDenied("You do not have clearance to inspect this case dossier.")

    # Handle Forms: Note Submission & Status Update
    if request.method == "POST":
        action = request.POST.get("action")

        if action == "add_note":
            note_form = CaseNoteForm(request.POST)
            if note_form.is_valid():
                note_type = note_form.cleaned_data["note_type"] if is_staff else CaseNote.NoteType.STUDENT_COMMUNICATION
                add_case_note(
                    case=case,
                    content=note_form.cleaned_data["content"],
                    note_type=note_type,
                    user=user
                )
                messages.success(request, "Case note recorded.")
                return redirect("affairs:case_dossier", pk=pk)

        elif action == "update_case" and is_staff:
            update_form = CaseUpdateForm(request.POST, instance=case)
            if update_form.is_valid():
                update_case_status(
                    case=case,
                    status=update_form.cleaned_data["status"],
                    user=user,
                    summary=update_form.cleaned_data["resolution_summary"],
                    grant_amount=update_form.cleaned_data["grant_amount_approved"],
                    hearing_date=update_form.cleaned_data["hearing_date"],
                    hearing_location=update_form.cleaned_data["hearing_location"],
                    assigned_to=update_form.cleaned_data["assigned_to"],
                )
                messages.success(request, f"Case {case.case_number} updated.")
                return redirect("affairs:case_dossier", pk=pk)

    update_form = CaseUpdateForm(instance=case) if is_staff else None
    note_form = CaseNoteForm()

    # Student Welfare Metrics
    student = case.student
    student_cases_count = student.affairs_cases.count()
    conduct_violations = student.affairs_cases.filter(category=AffairsCase.Category.CONDUCT).count()

    return render(request, "affairs/dossier.html", {
        "case": case,
        "student": student,
        "is_staff": is_staff,
        "update_form": update_form,
        "note_form": note_form,
        "notes": case.notes.select_related("author").all(),
        "student_cases_count": student_cases_count,
        "conduct_violations": conduct_violations,
    })


@login_required
def case_create_view(request):
    """Log New Student Affairs Case or Welfare Incident."""
    user = request.user
    is_student = user.has_role(R.STUDENT) and not user.has_role(*R.STAFF_ROLES)

    if request.method == "POST":
        form = CaseCreateForm(request.POST, is_student=is_student)
        if form.is_valid():
            student = user.student_profile if is_student else form.cleaned_data["student"]
            priority = AffairsCase.Priority.P3 if is_student else form.cleaned_data["priority"]

            case = create_case(
                student=student,
                category=form.cleaned_data["category"],
                subject=form.cleaned_data["subject"],
                description=form.cleaned_data["description"],
                priority=priority,
                requested_relief=form.cleaned_data.get("requested_relief", ""),
                user=user,
            )
            messages.success(request, f"Case {case.case_number} successfully logged.")
            return redirect("affairs:case_dossier", pk=case.pk)
    else:
        student_id = request.GET.get("student")
        initial = {}
        if student_id:
            initial["student"] = student_id
        form = CaseCreateForm(initial=initial, is_student=is_student)

    return render(request, "affairs/case_create.html", {
        "form": form,
        "is_student": is_student,
    })


@login_required
def my_cases_view(request):
    """Student portal self-service view of filed welfare requests and grievance tickets."""
    user = request.user
    student = getattr(user, "student_profile", None)
    if not student:
        raise Http404("Student profile not found.")

    cases = student.affairs_cases.all()
    return render(request, "affairs/my_cases.html", {
        "student": student,
        "cases": cases,
    })


@login_required
def export_cases_csv(request):
    """Export affairs case ledger to CSV."""
    require_affairs_staff(request.user)

    cases = AffairsCase.objects.select_related("student", "student__user", "student__program", "assigned_to").all()

    response = HttpResponse(content_type="text/csv")
    response["Content-Disposition"] = f'attachment; filename="student_affairs_cases_{timezone.localdate()}.csv"'

    writer = csv.writer(response)
    writer.writerow(["Case Number", "Student ID", "Student Name", "Program", "Category", "Priority", "Status", "Subject", "Grant Approved", "Assigned Officer", "Filed Date"])

    for c in cases:
        writer.writerow([
            c.case_number,
            c.student.student_number,
            c.student.full_name,
            c.student.program.code if c.student.program else "",
            c.get_category_display(),
            c.get_priority_display(),
            c.get_status_display(),
            c.subject,
            str(c.grant_amount_approved or "0.00"),
            c.assigned_to.full_name if c.assigned_to else "Unassigned",
            c.created_at.strftime("%Y-%m-%d %H:%M"),
        ])

    audit.log("export.affairs_ledger", request.user, actor=request.user)
    return response
