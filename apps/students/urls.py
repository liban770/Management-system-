import csv
import hashlib

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import path

from apps.accounts import roles as R
from apps.audit import services as audit
from apps.core.permissions import require_roles
from apps.institutions.models import AcademicProgram, Department, Faculty

from .forms import DocumentForm, StatusChangeForm, StudentEditForm, StudentSelfEditForm
from .models import Student, StudentDocument
from .services import change_status, students_for

STAFF = (R.UNI_ADMIN, R.REGISTRAR, R.DEAN, R.HOD, R.STUDENT_AFFAIRS, R.LECTURER)
RECORDS = (R.REGISTRAR, R.UNI_ADMIN)


def _filtered(request):
    qs = students_for(request.user)
    q = request.GET.get("q", "").strip()
    if q:
        qs = qs.filter(Q(student_number__icontains=q) | Q(user__first_name__icontains=q) | Q(user__last_name__icontains=q)
                       | Q(user__email__icontains=q))
    for key, lookup in (("faculty", "program__department__faculty_id"), ("department", "program__department_id"),
                        ("program", "program_id"), ("status", "enrollment_status")):
        v = request.GET.get(key)
        if v:
            qs = qs.filter(**{lookup: v})
    return qs, q


@login_required
def student_list(request):
    require_roles(request.user, *STAFF)
    qs, q = _filtered(request)
    page = Paginator(qs, 20).get_page(request.GET.get("page"))
    return render(request, "students/list.html", {
        "page": page, "q": q, "faculties": Faculty.objects.all(), "departments": Department.objects.all(),
        "programs": AcademicProgram.objects.all(), "statuses": Student.Status.choices, "f": request.GET,
        "querystring": "&".join(f"{k}={v}" for k, v in request.GET.items() if k != "page"),
        "can_export": request.user.has_role(*RECORDS),
    })


@login_required
def student_export(request):
    require_roles(request.user, *RECORDS)  # bulk personal-data export is restricted + logged
    qs, _ = _filtered(request)
    audit.log("export.students", model_label="students.Student", reason=f"filters={dict(request.GET)}; rows={qs.count()}")
    resp = HttpResponse(content_type="text/csv")
    resp["Content-Disposition"] = 'attachment; filename="students.csv"'
    w = csv.writer(resp)
    w.writerow(["Student number", "Name", "Email", "Program", "Department", "Status", "Level"])
    for s in qs:
        w.writerow([s.student_number, s.user.full_name, s.user.email, s.program.code, s.program.department.code,
                    s.enrollment_status, s.current_academic_level])
    return resp


def _get_student(request, pk):
    return get_object_or_404(students_for(request.user), pk=pk)


@login_required
def student_detail(request, pk):
    s = _get_student(request, pk)
    is_self = s.user_id == request.user.id
    can_edit = request.user.has_role(*RECORDS)
    can_status = request.user.has_role(*RECORDS)
    status_form = StatusChangeForm(s, request.POST or None) if can_status and s.enrollment_status in Student.TRANSITIONS and Student.TRANSITIONS[s.enrollment_status] else None
    if request.method == "POST" and "change_status" in request.POST and status_form is not None:
        if status_form.is_valid():
            try:
                change_status(s, status_form.cleaned_data["new_status"], request.user, status_form.cleaned_data["reason"])
                messages.success(request, "Status updated.")
                return redirect("students:detail", pk=s.pk)
            except ValidationError as e:
                status_form.add_error(None, e)
    can_docs = can_edit or is_self
    doc_form = DocumentForm(prefix="doc")
    if request.method == "POST" and "upload_doc" in request.POST and can_docs:
        doc_form = DocumentForm(request.POST, request.FILES, prefix="doc")
        if doc_form.is_valid():
            d = doc_form.save(commit=False)
            d.student, d.uploaded_by = s, request.user
            d.save()
            audit.log("student.document_upload", d, new={"type": d.document_type})
            messages.success(request, "Document uploaded.")
            return redirect("students:detail", pk=s.pk)
    show_docs = can_edit or is_self
    return render(request, "students/detail.html", {
        "s": s, "status_form": status_form, "can_edit": can_edit, "is_self": is_self,
        "history": s.status_history.select_related("changed_by"),
        "enrollments": s.enrollments.select_related("semester", "academic_year"),
        "registrations": s.registrations.select_related("offering__course", "offering__semester")[:30],
        "documents": s.documents.all() if show_docs else [], "doc_form": doc_form, "can_docs": can_docs,
        "show_docs": show_docs,
    })


@login_required
def student_edit(request, pk):
    s = _get_student(request, pk)
    is_self = s.user_id == request.user.id
    if not (request.user.has_role(*RECORDS) or is_self):
        raise PermissionDenied
    Form = StudentEditForm if request.user.has_role(*RECORDS) else StudentSelfEditForm
    old = audit.snapshot(s)
    form = Form(request.POST or None, instance=s)
    if request.method == "POST" and form.is_valid():
        saved = form.save()
        audit.log("student.update", saved, old=old, new=audit.snapshot(saved))
        messages.success(request, "Profile updated.")
        return redirect("students:detail", pk=s.pk)
    return render(request, "core/crud_form.html", {"form": form, "object": s, "cfg": type("c", (), {"singular": "Student profile", "title": "Students"}),
                                                    "back_url": f"/students/{s.pk}/"})


@login_required
def document_download(request, pk):
    d = get_object_or_404(StudentDocument.objects.select_related("student"), pk=pk)
    s = get_object_or_404(students_for(request.user), pk=d.student_id)
    if not (request.user.has_role(*RECORDS) or s.user_id == request.user.id):
        raise PermissionDenied
    audit.log("document.download", d)
    try:
        return FileResponse(d.file.open("rb"), as_attachment=True, filename=d.file.name.rsplit("/", 1)[-1])
    except FileNotFoundError:
        raise Http404


@login_required
def digital_id(request, pk=None):
    """Official Digital Academic ID & Campus Pass matching mobile_digital_academic_id_profile design."""
    if pk is None:
        student = getattr(request.user, "student_profile", None)
        if not student:
            raise PermissionDenied("Digital Academic ID is available for enrolled students or via a student record.")
    else:
        student = _get_student(request, pk)

    from apps.examinations.services import calculate_student_gpa
    from apps.verification.models import IssuedCredential

    gpa_data = calculate_student_gpa(student)
    proof_digest = hashlib.sha256(
        f"UOS-ID-{student.student_number}-{student.admission_date}".encode("utf-8")
    ).hexdigest().upper()
    ledger_proof = f"#{proof_digest[:3]}-{proof_digest[3:6]}"
    active_regs = student.registrations.filter(status="registered").select_related("offering__course")
    latest_cred = (
        IssuedCredential.objects.filter(student=student, status=IssuedCredential.Status.VERIFIED)
        .order_by("-issued_at")
        .first()
    )
    is_active_pass = student.enrollment_status in (Student.Status.ENROLLED, Student.Status.ACTIVE)

    access_zones = [
        {"name": "Campus Turnstiles & Main Gate", "code": "GATE-NFC", "granted": is_active_pass},
        {"name": "University Research Library", "code": "LIB-24H", "granted": is_active_pass},
        {"name": f"{student.program.department.code} Department Labs", "code": "LAB-SEC", "granted": is_active_pass and active_regs.exists()},
        {"name": "Examination Hall Clearance", "code": "EXAM-OK", "granted": is_active_pass and not student.financial_hold},
    ]

    return render(
        request,
        "students/digital_id.html",
        {
            "s": student,
            "gpa_data": gpa_data,
            "ledger_proof": ledger_proof,
            "proof_digest": proof_digest,
            "active_regs": active_regs,
            "latest_cred": latest_cred,
            "is_active_pass": is_active_pass,
            "access_zones": access_zones,
            "valid_thru_year": student.admission_date.year + 4 if student.admission_date else 2029,
        },
    )


app_name = "students"
urlpatterns = [
    path("", student_list, name="list"),
    path("export/", student_export, name="export"),
    path("digital-id/", digital_id, name="my_digital_id"),
    path("<int:pk>/", student_detail, name="detail"),
    path("<int:pk>/id-card/", digital_id, name="digital_id"),
    path("<int:pk>/edit/", student_edit, name="edit"),
    path("documents/<int:pk>/", document_download, name="document"),
]
