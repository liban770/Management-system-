from decimal import Decimal
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Count, Q, Sum
from django.utils import timezone

from apps.audit import services as audit
from apps.notifications.services import notify

from .models import AffairsCase, CaseNote


@transaction.atomic
def create_case(student, category, subject, description, priority="p3", requested_relief="", grant_amount=None, user=None):
    """
    Files an official student affairs case or incident report.
    """
    year = timezone.now().year
    seq = AffairsCase.objects.filter(created_at__year=year).count() + 1
    case_no = f"CAS-{year}-{seq:04d}"

    case = AffairsCase.objects.create(
        case_number=case_no,
        student=student,
        category=category,
        priority=priority,
        subject=subject,
        description=description,
        requested_relief=requested_relief,
        grant_amount_approved=grant_amount,
        created_by=user,
        status=AffairsCase.Status.SUBMITTED,
    )

    audit.log(
        "affairs.case_created",
        case,
        actor=user,
        new={"case_number": case_no, "student": student.student_number, "category": category, "priority": priority}
    )

    # Notify student
    notify(
        student.user,
        f"Case Filed: {case_no}",
        body=f"Your {case.get_category_display()} case '{subject}' has been submitted for triage.",
        url=f"/affairs/case/{case.pk}/",
        dedupe_key=f"case-file-{case.pk}"
    )

    return case


@transaction.atomic
def update_case_status(case, status, user=None, summary="", grant_amount=None, hearing_date=None, hearing_location="", assigned_to=None):
    """
    Updates case progress, schedules hearings, approves micro-grants, or resolves the dossier.
    """
    old_status = case.status
    case.status = status

    if grant_amount is not None:
        case.grant_amount_approved = grant_amount
    if hearing_date is not None:
        case.hearing_date = hearing_date
    if hearing_location:
        case.hearing_location = hearing_location
    if assigned_to is not None:
        case.assigned_to = assigned_to

    if status in [AffairsCase.Status.RESOLVED, AffairsCase.Status.CLOSED]:
        case.resolved_at = timezone.now()
        case.resolved_by = user
        if summary:
            case.resolution_summary = summary
    elif summary:
        case.resolution_summary = summary

    case.save()

    # Log internal decision note
    if summary:
        CaseNote.objects.create(
            case=case,
            author=user,
            note_type=CaseNote.NoteType.DECISION,
            content=f"Status transitioned to '{case.get_status_display()}'. Resolution/Note: {summary}"
        )

    audit.log(
        "affairs.case_status_updated",
        case,
        actor=user,
        old={"status": old_status},
        new={"status": status, "summary": summary}
    )

    notify(
        case.student.user,
        f"Case Updated: {case.case_number}",
        body=f"Your case status has updated to: {case.get_status_display()}.",
        url=f"/affairs/case/{case.pk}/",
        dedupe_key=f"case-upd-{case.pk}-{timezone.now().timestamp()}"
    )

    return case


def add_case_note(case, content, note_type="internal", user=None):
    """
    Appends an internal note or formal communication to a case dossier.
    """
    note = CaseNote.objects.create(
        case=case,
        author=user,
        note_type=note_type,
        content=content,
    )

    if note_type == CaseNote.NoteType.STUDENT_COMMUNICATION:
        notify(
            case.student.user,
            f"Officer Message on Case {case.case_number}",
            body=content[:150] + ("..." if len(content) > 150 else ""),
            url=f"/affairs/case/{case.pk}/",
            dedupe_key=f"case-msg-{note.pk}"
        )

    return note


def get_affairs_kpis():
    """
    Computes top-level Student Affairs Workstation metrics:
    - Active Caseload
    - Critical & Urgent (P1/P2)
    - Welfare Micro-Grants Total ($) & Count
    - Honor & Disciplinary Cases
    - Category-based queue totals
    """
    all_cases = AffairsCase.objects.all()
    active_cases = all_cases.exclude(status__in=[AffairsCase.Status.RESOLVED, AffairsCase.Status.CLOSED])

    active_count = active_cases.count()
    critical_count = active_cases.filter(priority__in=[AffairsCase.Priority.P1, AffairsCase.Priority.P2]).count()

    grants_total = all_cases.aggregate(s=Sum("grant_amount_approved"))["s"] or Decimal("0.00")
    grants_count = all_cases.filter(grant_amount_approved__gt=Decimal("0.00")).count()

    disciplinary_count = active_cases.filter(category=AffairsCase.Category.CONDUCT).count()
    hearings_pending = active_cases.filter(status=AffairsCase.Status.HEARING).count()

    # Category counts
    cat_counts = {
        cat: active_cases.filter(category=cat).count()
        for cat, _ in AffairsCase.Category.choices
    }
    cat_counts["resolved"] = all_cases.filter(status__in=[AffairsCase.Status.RESOLVED, AffairsCase.Status.CLOSED]).count()

    return {
        "active_caseload": active_count,
        "critical_urgent": critical_count,
        "welfare_grants_total": grants_total,
        "welfare_grants_count": grants_count,
        "disciplinary_count": disciplinary_count,
        "hearings_pending": hearings_pending,
        "cat_counts": cat_counts,
    }
