from apps.institutions.models import InstitutionProfile

from .models import ClassSession


def _minutes(t):
    return t.hour * 60 + t.minute


def _dates_overlap(a_from, a_until, b_from, b_until):
    a_from, b_from = a_from or __import__("datetime").date.min, b_from or __import__("datetime").date.min
    a_until, b_until = a_until or __import__("datetime").date.max, b_until or __import__("datetime").date.max
    return a_from <= b_until and b_from <= a_until


def find_conflicts(offering, day, start, end, room, eff_from=None, eff_until=None, exclude_pk=None):
    """Return a list of human-readable conflict/validation messages (empty = OK)."""
    errors = []
    profile = InstitutionProfile.get()
    if start >= end:
        return ["End time must be after the start time."]
    duration = _minutes(end) - _minutes(start)
    if duration < profile.min_class_minutes or duration > profile.max_class_minutes:
        errors.append(f"Class duration must be between {profile.min_class_minutes} and {profile.max_class_minutes} minutes.")
    if start < profile.working_day_start or end > profile.working_day_end:
        errors.append(f"Classes must fall within working hours ({profile.working_day_start:%H:%M}-{profile.working_day_end:%H:%M}).")
    if eff_from and eff_until and eff_until < eff_from:
        errors.append("'Effective until' cannot be before 'effective from'.")

    others = (ClassSession.objects.filter(offering__semester=offering.semester, day_of_week=day)
              .exclude(offering__status="cancelled").select_related("offering__course", "offering__lecturer", "room"))
    if exclude_pk:
        others = others.exclude(pk=exclude_pk)
    for o in others:
        if not (start < o.end_time and o.start_time < end):
            continue
        if not _dates_overlap(eff_from, eff_until, o.effective_from, o.effective_until):
            continue
        label = f"{o.offering.course.code} {o.start_time:%H:%M}-{o.end_time:%H:%M}"
        if o.room_id == room.pk:
            errors.append(f"Room {room} is already booked by {label}.")
        if offering.lecturer_id and o.offering.lecturer_id == offering.lecturer_id and o.offering_id != offering.pk:
            errors.append(f"Lecturer {offering.lecturer} is already teaching {label}.")
        if o.offering_id != offering.pk and o.offering.class_group == offering.class_group:
            errors.append(f"Student group {offering.class_group} already has {label} at that time.")
    # remove duplicate messages preserving order
    return list(dict.fromkeys(errors))


def student_conflicts(student, offering, ignore_offering_ids=()):
    """Timetable clashes between `offering` and the student's other live registrations in the same semester."""
    from apps.registration.models import CourseRegistration

    mine = ClassSession.objects.filter(
        offering__registrations__student=student, offering__registrations__status__in=CourseRegistration.ACTIVE_STATES,
        offering__semester=offering.semester).exclude(offering=offering).exclude(offering_id__in=ignore_offering_ids).select_related("offering__course")
    clashes = []
    for new in offering.sessions.all():
        for m in mine:
            if (m.day_of_week == new.day_of_week and new.start_time < m.end_time and m.start_time < new.end_time
                    and _dates_overlap(new.effective_from, new.effective_until, m.effective_from, m.effective_until)):
                clashes.append(f"{m.offering.course.code} ({m.get_day_of_week_display()} {m.start_time:%H:%M}-{m.end_time:%H:%M})")
    return list(dict.fromkeys(clashes))
