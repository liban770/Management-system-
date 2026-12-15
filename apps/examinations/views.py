import hashlib
from decimal import Decimal
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.http import Http404, HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from apps.academics.models import CourseOffering
from apps.accounts import roles as R
from apps.accounts.scopes import scoped_department_ids
from apps.audit import services as audit
from apps.institutions.models import Semester
from apps.students.models import Student

from .forms import AssessmentForm, GradeAmendmentForm
from .models import Assessment, AssessmentResult, GradeAmendment, GradeSheet, StudentCourseGrade
from .services import (
    approve_by_dean,
    calculate_student_gpa,
    decide_grade_amendment,
    endorse_by_hod,
    evaluate_grade_sheet,
    publish_results,
    request_grade_amendment,
    submit_to_hod,
    sync_calculated_grades,
)


@login_required
def grade_sheet_list(request):
    """List course offerings with grade sheet statuses."""
    user = request.user
    if user.has_role(R.STUDENT) and not user.has_role(*R.STAFF_ROLES):
        return redirect("examinations:my_results")

    # Filter offerings based on institutional role
    offerings = CourseOffering.objects.select_related("course", "course__department", "semester", "lecturer").all()

    dept_ids = scoped_department_ids(user)
    if dept_ids is not None:
        if user.has_role(R.LECTURER) and not user.has_role(R.HOD, R.DEAN, R.REGISTRAR, R.UNI_ADMIN):
            offerings = offerings.filter(lecturer=user)
        else:
            offerings = offerings.filter(course__department_id__in=dept_ids)

    # Optional semester filter
    semester_id = request.GET.get("semester")
    if semester_id:
        offerings = offerings.filter(semester_id=semester_id)
    else:
        # Default to current active semester if available
        curr_sem = Semester.objects.filter(status="active").first()
        if curr_sem:
            offerings = offerings.filter(semester=curr_sem)

    q = request.GET.get("q", "").strip()
    if q:
        offerings = offerings.filter(course__code__icontains=q) | offerings.filter(course__title__icontains=q)

    # Ensure grade sheet exists for each offering displayed
    offerings_list = list(offerings.order_by("course__code"))
    for off in offerings_list:
        if not hasattr(off, "grade_sheet"):
            GradeSheet.objects.get_or_create(offering=off)

    semesters = Semester.objects.all().order_by("-start_date")

    return render(request, "examinations/list.html", {
        "offerings": offerings_list,
        "semesters": semesters,
        "selected_semester": semester_id or (curr_sem.id if 'curr_sem' in locals() and curr_sem else None),
        "query": q,
    })


@login_required
def grade_sheet_detail(request, pk):
    """Comprehensive Grade Entry & Evaluation Sheet matching mockup."""
    grade_sheet = get_object_or_404(
        GradeSheet.objects.select_related(
            "offering", "offering__course", "offering__course__department",
            "offering__course__department__faculty", "offering__semester",
            "submitted_by", "endorsed_by", "approved_by", "published_by"
        ),
        pk=pk
    )
    offering = grade_sheet.offering
    user = request.user

    # Scoping / Permission Check
    dept = offering.course.department
    is_instructor = (offering.lecturer_id == user.pk)
    is_hod = dept.head_id == user.pk or user.has_role(R.HOD)
    is_dean = (dept.faculty.dean_id == user.pk if dept.faculty else False) or user.has_role(R.DEAN)
    is_registrar = user.has_role(R.REGISTRAR, R.UNI_ADMIN, R.SUPER_ADMIN)

    if not (is_instructor or is_hod or is_dean or is_registrar):
        raise PermissionDenied("You do not have academic clearance to view this grade sheet.")

    is_editable = (grade_sheet.status == GradeSheet.Status.DRAFT) and (is_instructor or is_registrar)

    # Handle POST Actions
    if request.method == "POST":
        action = request.POST.get("action")

        if action == "save_marks" and is_editable:
            # Batch update marks
            assessments = list(offering.assessments.all())
            saved_count = 0
            for key, val in request.POST.items():
                if key.startswith("mark_"):
                    # key format: mark_<student_id>_<assessment_id>
                    parts = key.split("_")
                    if len(parts) == 3:
                        s_id, a_id = parts[1], parts[2]
                        val_str = val.strip()
                        mark = Decimal(val_str) if val_str != "" else None
                        AssessmentResult.objects.update_or_create(
                            student_id=s_id,
                            assessment_id=a_id,
                            defaults={"marks_obtained": mark, "entered_by": user}
                        )
                        saved_count += 1
            messages.success(request, f"Saved assessment marks for {saved_count} entries.")
            return redirect("examinations:sheet_detail", pk=pk)

        elif action == "auto_calc":
            sync_calculated_grades(offering, user)
            messages.success(request, "Auto-calculation complete. Student composite totals and letter grades updated.")
            return redirect("examinations:sheet_detail", pk=pk)

        elif action == "add_assessment" and is_editable:
            form = AssessmentForm(request.POST)
            if form.is_valid():
                asm = form.save(commit=False)
                asm.offering = offering
                asm.save()
                audit.log("assessment.create", asm, actor=user, new={"title": asm.title, "weight": str(asm.weight)})
                messages.success(request, f"Assessment '{asm.title}' created.")
            else:
                messages.error(request, "Error adding assessment. Please verify weight and marks.")
            return redirect("examinations:sheet_detail", pk=pk)

        elif action == "delete_assessment" and is_editable:
            asm_id = request.POST.get("assessment_id")
            asm = get_object_or_404(Assessment, pk=asm_id, offering=offering)
            asm.delete()
            audit.log("assessment.delete", asm, actor=user)
            messages.success(request, f"Assessment '{asm.title}' removed.")
            return redirect("examinations:sheet_detail", pk=pk)

        elif action == "submit_to_hod":
            if not (is_instructor or is_registrar):
                raise PermissionDenied("Only the course lecturer or registrar may submit this grade sheet.")
            try:
                submit_to_hod(grade_sheet, user)
                messages.success(request, "Grade sheet successfully submitted to the Head of Department.")
            except ValidationError as e:
                messages.error(request, str(e.message if hasattr(e, 'message') else e))
            return redirect("examinations:sheet_detail", pk=pk)

        elif action == "endorse_by_hod":
            if not (is_hod or is_registrar):
                raise PermissionDenied("Only the Head of Department may endorse this grade sheet.")
            try:
                endorse_by_hod(grade_sheet, user)
                messages.success(request, "Grade sheet endorsed and forwarded to the Dean.")
            except ValidationError as e:
                messages.error(request, str(e))
            return redirect("examinations:sheet_detail", pk=pk)

        elif action == "approve_by_dean":
            if not (is_dean or is_registrar):
                raise PermissionDenied("Only the Dean may approve this grade sheet.")
            try:
                approve_by_dean(grade_sheet, user)
                messages.success(request, "Grade sheet officially approved and routed to Registrar for publishing.")
            except ValidationError as e:
                messages.error(request, str(e))
            return redirect("examinations:sheet_detail", pk=pk)

        elif action == "publish_results":
            if not is_registrar:
                raise PermissionDenied("Only the Registrar may publish official examination results.")
            try:
                publish_results(grade_sheet, user)
                messages.success(request, "Results officially published! Student grade records and course completions updated.")
            except ValidationError as e:
                messages.error(request, str(e))
            return redirect("examinations:sheet_detail", pk=pk)

    # Compute evaluation evaluation KPIs and student rows
    eval_data = evaluate_grade_sheet(offering)
    assessment_form = AssessmentForm()

    return render(request, "examinations/sheet.html", {
        "sheet": grade_sheet,
        "offering": offering,
        "eval_data": eval_data,
        "is_editable": is_editable,
        "is_instructor": is_instructor,
        "is_hod": is_hod,
        "is_dean": is_dean,
        "is_registrar": is_registrar,
        "assessment_form": assessment_form,
    })


@login_required
def my_results(request):
    """Student portal for reviewing published semester examination results."""
    user = request.user
    student = None
    if user.has_role(R.STUDENT):
        student = getattr(user, "student_profile", None)
    
    # Staff previewing a student
    student_id = request.GET.get("student_id")
    if student_id and user.has_role(*R.STAFF_ROLES):
        student = get_object_or_404(Student, pk=student_id)

    if not student:
        raise Http404("Student profile not found.")

    gpa_data = calculate_student_gpa(student)

    return render(request, "examinations/my_results.html", {
        "student": student,
        "gpa_data": gpa_data,
    })


@login_required
def official_transcript(request, student_id=None):
    """
    Official Academic Transcript & Credential Issuance matching mockup.
    Includes FERPA-compliant signing seal and full term-by-term dossier.
    """
    user = request.user
    if student_id:
        student_profile = getattr(user, "student_profile", None)
        if not user.has_role(*R.STAFF_ROLES) and (student_profile is None or student_profile.pk != student_id):
            raise PermissionDenied("You do not have clearance to access this transcript.")
        student = get_object_or_404(Student.objects.select_related("user", "program", "program__department"), pk=student_id)
    else:
        if user.has_role(R.STUDENT):
            student = getattr(user, "student_profile", None)
            if not student:
                raise Http404("Student record not found.")
        else:
            first_student = Student.objects.first()
            if not first_student:
                raise Http404("No students registered in system.")
            return redirect("examinations:transcript_view", student_id=first_student.pk)

    gpa_data = calculate_student_gpa(student)

    from apps.verification.models import IssuedCredential
    from apps.verification.services import issue_credential

    # Handle registrar cryptographic seal issuance action (anchors in Public Verification Registry)
    if request.method == "POST" and "sign_and_issue" in request.POST:
        if not user.has_role(R.REGISTRAR, R.UNI_ADMIN, R.SUPER_ADMIN):
            raise PermissionDenied("Only the Registrar may sign and issue official transcripts.")
        recipient = request.POST.get("recipient_name", "").strip()
        cred = issue_credential(
            student=student,
            credential_type=IssuedCredential.CredentialType.TRANSCRIPT,
            issued_by=user,
            recipient_name=recipient,
        )
        audit.log("transcript.issued", student, actor=user, new={"serial": cred.serial_number, "hash": cred.document_hash})
        messages.success(
            request,
            f"Official transcript {cred.serial_number} cryptographically sealed and anchored at Block #{cred.block_number:,}.",
        )
        return redirect("examinations:transcript_view", student_id=student.pk)

    latest_cred = (
        IssuedCredential.objects.filter(
            student=student,
            credential_type=IssuedCredential.CredentialType.TRANSCRIPT,
            status=IssuedCredential.Status.VERIFIED,
        )
        .order_by("-issued_at")
        .first()
    )

    if latest_cred:
        verification_hash = latest_cred.document_hash
        transcript_serial = latest_cred.serial_number
        issued_at = latest_cred.issued_at
    else:
        raw_hash_str = f"UOS-TRANSCRIPT-{student.student_number}-{gpa_data['cgpa']}-{gpa_data['total_earned_credits']}"
        verification_hash = hashlib.sha256(raw_hash_str.encode("utf-8")).hexdigest().upper()
        transcript_serial = f"TR-{timezone.now().year}-{student.pk:05d}"
        issued_at = timezone.now()

    return render(request, "examinations/transcript.html", {
        "student": student,
        "gpa_data": gpa_data,
        "transcript_serial": transcript_serial,
        "verification_hash": verification_hash,
        "issued_at": issued_at,
        "latest_credential": latest_cred,
        "is_registrar": user.has_role(R.REGISTRAR, R.UNI_ADMIN, R.SUPER_ADMIN),
    })


@login_required
def grade_amendment_request(request, grade_id):
    """Lecturer requests a formal grade amendment for a published result."""
    course_grade = get_object_or_404(
        StudentCourseGrade.objects.select_related("offering", "offering__course", "student", "student__user"),
        pk=grade_id
    )
    user = request.user
    if not (course_grade.offering.lecturer_id == user.pk or user.has_role(R.REGISTRAR, R.UNI_ADMIN)):
        raise PermissionDenied("Only the assigned instructor or registrar may request an amendment.")

    if not course_grade.is_published:
        messages.warning(request, "This grade is not yet published. You may adjust marks directly on the grade sheet.")
        return redirect("examinations:sheet_detail", pk=course_grade.grade_sheet_id)

    if request.method == "POST":
        form = GradeAmendmentForm(request.POST)
        if form.is_valid():
            amend = request_grade_amendment(
                course_grade=course_grade,
                new_score=form.cleaned_data["new_score"],
                reason=form.cleaned_data["reason"],
                requested_by=user
            )
            messages.success(request, f"Grade amendment petition #{amend.pk} submitted for approval.")
            return redirect("examinations:amendment_list")
    else:
        form = GradeAmendmentForm(initial={"new_score": course_grade.total_score})

    return render(request, "examinations/amendment_request.html", {
        "form": form,
        "course_grade": course_grade,
    })


@login_required
def grade_amendment_list(request):
    """List of pending and historical grade amendment petitions."""
    user = request.user
    if not user.has_role(*R.STAFF_ROLES):
        raise PermissionDenied("Access restricted to academic staff.")

    amendments = GradeAmendment.objects.select_related(
        "course_grade", "course_grade__student", "course_grade__offering__course",
        "requested_by", "approved_by"
    ).all().order_by("-created_at")

    can_decide = user.has_role(R.REGISTRAR, R.DEAN, R.HOD, R.UNI_ADMIN, R.SUPER_ADMIN)

    if request.method == "POST" and can_decide:
        amend_id = request.POST.get("amendment_id")
        decision = request.POST.get("decision")  # "approve" or "reject"
        amend = get_object_or_404(GradeAmendment, pk=amend_id)
        if amend.status == GradeAmendment.Status.PENDING:
            decide_grade_amendment(amend, approved=(decision == "approve"), approved_by=user)
            messages.success(request, f"Amendment #{amend.pk} has been {decision}d.")
        return redirect("examinations:amendment_list")

    return render(request, "examinations/amendment_list.html", {
        "amendments": amendments,
        "can_decide": can_decide,
    })
