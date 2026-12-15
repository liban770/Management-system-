from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.accounts import roles as R
from apps.accounts.scopes import scoped_department_ids
from apps.audit import services as audit
from apps.institutions.models import InstitutionProfile
from apps.notifications.services import notify
from apps.timetable.services import student_conflicts

from .models import CourseRegistration, RegistrationLog

OVERRIDABLE = {"prereq", "capacity"}


def active_regs(student, semester=None):
    qs = student.registrations.filter(status__in=CourseRegistration.ACTIVE_STATES).select_related("offering__course")
    return qs.filter(offering__semester=semester) if semester else qs


def seats_taken(offering):
    return offering.registrations.filter(status__in=CourseRegistration.ACTIVE_STATES).count()


def validate(student, offering, overrides=()):
    """Return list of (code, message). Empty list => registration is allowed (BR-003..BR-006)."""
    from apps.students.models import CourseCompletion

    profile = InstitutionProfile.get()
    errs = []
    if not student.can_register:
        errs.append(("eligibility", f"Student status '{student.get_enrollment_status_display()}' is not eligible to register."))
    if profile.block_registration_on_hold and student.financial_hold:
        errs.append(("financial", "A financial hold prevents registration."))
    if not offering.semester.registration_open:
        errs.append(("window", "The registration period is not open for this semester."))
    if offering.status != "open":
        errs.append(("offering", "This course offering is not open."))
    if offering.course.status != "active":
        errs.append(("offering", "This course is inactive."))
    if CourseRegistration.objects.filter(student=student, offering=offering, status__in=CourseRegistration.ACTIVE_STATES).exists():
        errs.append(("duplicate", "Already registered for this course offering."))
    if CourseCompletion.objects.filter(student=student, course=offering.course, passed=True).exists():
        errs.append(("passed", "This course has already been passed."))

    passed = set(CourseCompletion.objects.filter(student=student, passed=True).values_list("course_id", flat=True))
    missing = [p for p in offering.course.prerequisites.all() if p.pk not in passed]
    if missing and "prereq" not in overrides:
        errs.append(("prereq", "Missing prerequisites: " + ", ".join(p.code for p in missing)))
    if seats_taken(offering) >= offering.capacity and "capacity" not in overrides:
        errs.append(("capacity", f"Course is full ({offering.capacity}/{offering.capacity})."))

    load = sum(r.offering.course.credit_hours for r in active_regs(student, offering.semester))
    if load + offering.course.credit_hours > profile.max_credit_load:
        errs.append(("load", f"Credit load would be {load + offering.course.credit_hours}; the maximum is {profile.max_credit_load}."))
    clashes = student_conflicts(student, offering)
    if clashes:
        errs.append(("timetable", "Timetable conflict with " + ", ".join(clashes)))
    return errs


@transaction.atomic
def register(student, offering, by, overrides=(), reason=""):
    from apps.academics.models import CourseOffering

    offering = CourseOffering.objects.select_for_update().select_related("course", "semester").get(pk=offering.pk)
    overrides = set(overrides) & OVERRIDABLE
    if overrides and not reason.strip():
        raise ValidationError("A reason is required to record an exception.")
    errs = validate(student, offering, overrides)
    if errs:
        raise ValidationError([m for _, m in errs])
    profile = InstitutionProfile.get()
    staff_override = bool(overrides)
    level = "" if (profile.registration_approval == "auto" or staff_override) else profile.registration_approval
    status = CourseRegistration.Status.PENDING if level else CourseRegistration.Status.REGISTERED
    try:
        reg = CourseRegistration.objects.create(
            student=student, offering=offering, status=status, approval_level=level,
            approved_by=by if (staff_override and by != student.user) else None,
            override_reason=(f"Exception: {', '.join(sorted(overrides))}. {reason}" if overrides else ""))
    except IntegrityError:
        raise ValidationError("Already registered for this course offering.")
    RegistrationLog.objects.create(registration=reg, action="register", note=reason or status, by=by)
    audit.log("registration.create", reg, actor=by, new={"status": status, "offering": str(offering), "overrides": sorted(overrides)}, reason=reason)
    notify(student.user, f"Registration {'received' if level else 'confirmed'}: {offering.course.code}", url="/registration/",
           dedupe_key=f"reg-{reg.pk}-{status}")
    return reg


@transaction.atomic
def drop(reg, by, reason="", staff=False):
    if reg.status not in CourseRegistration.ACTIVE_STATES:
        raise ValidationError("This registration is not active.")
    if not staff and not reg.offering.semester.registration_open:
        raise ValidationError("The add/drop period has closed. Submit a request to the Registrar.")
    reg.status, reg.dropped_at = CourseRegistration.Status.DROPPED, timezone.now()
    reg.save(update_fields=["status", "dropped_at"])
    RegistrationLog.objects.create(registration=reg, action="drop", note=reason, by=by)  # history is kept, never deleted
    audit.log("registration.drop", reg, actor=by, reason=reason)
    return reg


def drop_all_active(student, by, reason):
    for reg in student.registrations.filter(status__in=CourseRegistration.ACTIVE_STATES):
        drop(reg, by, reason, staff=True)


def can_approve(user, reg):
    if user.has_role(R.REGISTRAR, R.UNI_ADMIN):
        return True
    if reg.approval_level == "department" and user.has_role(R.HOD):
        ids = scoped_department_ids(user)
        return ids is None or reg.offering.course.department_id in ids
    return False


@transaction.atomic
def decide(reg, by, approve, reason=""):
    if reg.status != CourseRegistration.Status.PENDING:
        raise ValidationError("This registration is not awaiting approval.")
    if not can_approve(by, reg):
        raise PermissionDenied
    if approve and seats_taken(reg.offering) > reg.offering.capacity:
        raise ValidationError("Capacity exceeded; an override is required.")
    reg.status = CourseRegistration.Status.REGISTERED if approve else CourseRegistration.Status.REJECTED
    reg.approved_by = by
    reg.save(update_fields=["status", "approved_by"])
    RegistrationLog.objects.create(registration=reg, action="approve" if approve else "reject", note=reason, by=by)
    audit.log("registration.approve" if approve else "registration.reject", reg, actor=by, reason=reason)
    notify(reg.student.user, f"Registration {'approved' if approve else 'declined'}: {reg.offering.course.code}",
           url="/registration/", dedupe_key=f"reg-{reg.pk}-{reg.status}")
    return reg
