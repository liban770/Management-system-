from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import Role, UserRole
from apps.accounts.roles import STUDENT
from apps.audit import services as audit
from apps.notifications.services import notify

from .models import ApplicationHistory, Applicant

User = get_user_model()


@transaction.atomic
def transition(applicant, new_status, by, reason=""):
    allowed = Applicant.TRANSITIONS.get(applicant.status, [])
    if new_status not in allowed or new_status == "enrolled":
        raise ValidationError(f"Cannot move an application from '{applicant.get_status_display()}' to '{new_status}'.")
    if new_status in Applicant.DECISION_STATES + ("info_required",) and not reason.strip():
        raise ValidationError("A reason is required to record this decision.")
    if new_status == "accepted" and not applicant.documents_verified:
        raise ValidationError("Documents must be verified before an applicant can be accepted.")
    old = applicant.status
    applicant.status = new_status
    if new_status in Applicant.DECISION_STATES:
        applicant.decision_reason, applicant.decided_by, applicant.decided_at = reason, by, timezone.now()
    if new_status == "submitted":
        applicant.submitted_at = timezone.now()
    applicant.save()
    ApplicationHistory.objects.create(applicant=applicant, from_status=old, to_status=new_status, reason=reason, changed_by=by)
    audit.log("admission.transition", applicant, actor=by, old={"status": old}, new={"status": new_status}, reason=reason)
    if applicant.user_id:
        notify(applicant.user, f"Application update: {applicant.get_status_display()}",
               url="", dedupe_key=f"app-{applicant.pk}-{new_status}", email=True)
    return applicant


@transaction.atomic
def enroll(applicant, by):
    """Convert an ACCEPTED applicant into a student record (distinct from admission approval)."""
    from apps.academics.models import Curriculum
    from apps.students.models import Enrollment, Student, StudentStatusHistory
    from apps.students.services import generate_student_number

    applicant = Applicant.objects.select_for_update().get(pk=applicant.pk)
    if applicant.status != Applicant.Status.ACCEPTED:
        raise ValidationError("Only accepted applicants can be enrolled.")
    if not applicant.documents_verified:
        raise ValidationError("Admission documents must be verified before enrollment.")
    if applicant.intake.status in ("completed", "archived"):
        raise ValidationError("The intake semester is closed.")

    email = applicant.email.lower()
    user = User.objects.filter(email=email).first()
    if user is None:
        parts = applicant.full_name.strip().split(" ", 1)
        user = User.objects.create_user(email=email, password=None, first_name=parts[0], last_name=parts[1] if len(parts) > 1 else "")
    elif hasattr(user, "student_profile"):
        raise ValidationError("A student record already exists for this email address.")
    role = Role.objects.get(code=STUDENT)
    if not UserRole.objects.filter(user=user, role=role, revoked_at__isnull=True).exists():
        UserRole.objects.create(user=user, role=role, assigned_by=by)

    curriculum = Curriculum.objects.filter(program=applicant.desired_program, status="active").order_by("-version").first()
    student = Student.objects.create(
        user=user, student_number=generate_student_number(), program=applicant.desired_program,
        curriculum=curriculum, intake=applicant.intake, admission_date=timezone.localdate(),
        enrollment_status=Student.Status.ENROLLED, date_of_birth=applicant.date_of_birth,
        phone=applicant.phone, address=applicant.address,
    )
    Enrollment.objects.create(student=student, academic_year=applicant.intake.academic_year, semester=applicant.intake, approved_by=by)
    StudentStatusHistory.objects.create(student=student, from_status="", to_status="enrolled", reason="Enrolled from application", changed_by=by)
    old = applicant.status
    applicant.status = Applicant.Status.ENROLLED
    applicant.user = user
    applicant.save()
    ApplicationHistory.objects.create(applicant=applicant, from_status=old, to_status="enrolled", reason=f"Student {student.student_number}", changed_by=by)
    audit.log("admission.enroll", student, actor=by, new={"applicant": applicant.application_number, "student_number": student.student_number})
    notify(user, "Welcome! Your enrollment is confirmed", url="/", dedupe_key=f"enrolled-{student.pk}", email=True)
    return student
