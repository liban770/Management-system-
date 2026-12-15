from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.accounts import roles as R
from apps.audit import services as audit

from .models import Student, StudentStatusHistory


def students_for(user):
    """Students the user may see (backend enforcement of record-level scope)."""
    from apps.accounts.scopes import has_global_scope, scoped_department_ids

    qs = Student.objects.select_related("user", "program__department__faculty")
    if has_global_scope(user):
        return qs
    q = Q(pk__in=[])
    ids = scoped_department_ids(user)
    if ids:
        q |= Q(program__department_id__in=ids)
    if user.has_role(R.LECTURER):
        q |= Q(registrations__offering__lecturer=user, registrations__status__in=["pending", "registered"])
    if user.has_role(R.STUDENT):
        q |= Q(user=user)
    return qs.filter(q).distinct()


def generate_student_number():
    year = timezone.localdate().year
    prefix = str(year)
    last = Student.objects.filter(student_number__startswith=prefix).order_by("-student_number").first()
    seq = int(last.student_number[len(prefix):]) + 1 if last else 1
    return f"{prefix}{seq:05d}"


@transaction.atomic
def change_status(student, new_status, by, reason=""):
    allowed = Student.TRANSITIONS.get(student.enrollment_status, [])
    if new_status not in allowed:
        raise ValidationError(f"Cannot change status from {student.get_enrollment_status_display()} to {new_status}.")
    if new_status in ("suspended", "withdrawn", "expelled", "on_leave") and not reason.strip():
        raise ValidationError("A reason is required for this status change.")
    old = student.enrollment_status
    student.enrollment_status = new_status
    student.save(update_fields=["enrollment_status"])
    StudentStatusHistory.objects.create(student=student, from_status=old, to_status=new_status, reason=reason, changed_by=by)
    audit.log("student.status_change", student, actor=by, old={"status": old}, new={"status": new_status}, reason=reason)
    if new_status in ("withdrawn", "suspended", "expelled", "graduated"):
        # Live registrations cannot continue; keep them as history by dropping.
        from apps.registration.services import drop_all_active
        drop_all_active(student, by, f"Student status changed to {new_status}")
