from decimal import Decimal

from apps.institutions.models import InstitutionProfile
from apps.notifications.services import notify

from .models import AttendanceRecord


def compute_rate(student, offering, profile=None):
    """Attendance rate per institutional policy (late/excused handling configurable). Only closed sessions count."""
    profile = profile or InstitutionProfile.get()
    attended, eligible = Decimal(0), Decimal(0)
    counts = {"present": 0, "absent": 0, "late": 0, "excused": 0}
    recs = AttendanceRecord.objects.filter(student=student, session__offering=offering, session__status="closed")
    for r in recs:
        counts[r.status] += 1
        if r.status == "present":
            attended += 1
            eligible += 1
        elif r.status == "absent":
            eligible += 1
        elif r.status == "late":
            eligible += 1
            attended += {"present": Decimal(1), "partial": profile.late_partial_weight, "absent": Decimal(0)}[profile.late_policy]
        elif r.status == "excused":
            if profile.excused_policy == "present":
                attended += 1
                eligible += 1
            elif profile.excused_policy == "absent":
                eligible += 1
            # 'exclude' => not counted at all
    rate = (attended / eligible * 100).quantize(Decimal("0.1")) if eligible else None
    below = rate is not None and rate < profile.attendance_threshold
    return {"counts": counts, "attended": attended, "eligible": eligible, "rate": rate, "below": below,
            "threshold": profile.attendance_threshold}


def warn_if_low(student, offering):
    """Notify once per student/offering (dedupe key) so warnings are rate-limited."""
    info = compute_rate(student, offering)
    if info["below"]:
        notify(student.user, f"Low attendance warning: {offering.course.code}",
               body=f"Your attendance is {info['rate']}%, below the {info['threshold']}% requirement.",
               url="/attendance/", dedupe_key=f"lowatt-{offering.pk}", email=True)
    return info
