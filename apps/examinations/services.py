from decimal import Decimal
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from apps.accounts import roles as R
from apps.audit import services as audit
from apps.notifications.services import notify
from apps.students.models import CourseCompletion, Student

from .models import Assessment, AssessmentResult, GradeAmendment, GradeSheet, GradingBand, StudentCourseGrade

DEFAULT_BANDS = [
    ("A", Decimal("90.00"), Decimal("100.00"), Decimal("4.00"), True, 1),
    ("B+", Decimal("85.00"), Decimal("89.99"), Decimal("3.50"), True, 2),
    ("B", Decimal("80.00"), Decimal("84.99"), Decimal("3.00"), True, 3),
    ("C+", Decimal("75.00"), Decimal("79.99"), Decimal("2.50"), True, 4),
    ("C", Decimal("70.00"), Decimal("74.99"), Decimal("2.00"), True, 5),
    ("D", Decimal("60.00"), Decimal("69.99"), Decimal("1.00"), True, 6),
    ("F", Decimal("0.00"), Decimal("59.99"), Decimal("0.00"), False, 7),
]


def ensure_default_grading_bands():
    if not GradingBand.objects.exists():
        for letter, min_s, max_s, gp, passed, order in DEFAULT_BANDS:
            GradingBand.objects.get_or_create(
                letter=letter,
                defaults={"min_score": min_s, "max_score": max_s, "grade_point": gp, "passed": passed, "display_order": order}
            )


def score_to_band(score):
    ensure_default_grading_bands()
    if score is None:
        return None
    score = Decimal(str(score))
    band = GradingBand.objects.filter(min_score__lte=score, max_score__gte=score).order_by("display_order").first()
    if not band:
        if score >= Decimal("100.00"):
            band = GradingBand.objects.order_by("display_order").first()
        else:
            band = GradingBand.objects.order_by("-display_order").first()
    return band


def get_roster(offering):
    return Student.objects.filter(
        registrations__offering=offering,
        registrations__status__in=["registered", "pending"]
    ).select_related("user", "program").distinct().order_by("student_number")


def evaluate_grade_sheet(offering):
    """
    Computes total weighted scores for all students, identifies validation errors,
    grade distribution, class average, high/low scores.
    """
    ensure_default_grading_bands()
    assessments = list(offering.assessments.all().order_by("created_at"))
    total_weight = sum(a.weight for a in assessments)
    roster = list(get_roster(offering))
    results_map = {(r.student_id, r.assessment_id): r for r in AssessmentResult.objects.filter(assessment__offering=offering)}
    grades_map = {g.student_id: g for g in StudentCourseGrade.objects.filter(offering=offering)}

    rows = []
    scores = []
    errors_count = 0
    missing_count = 0
    distribution = {"A": 0, "B": 0, "C": 0, "D": 0, "F": 0}

    for student in roster:
        student_results = []
        total_raw = Decimal("0.00")
        total_weighted = Decimal("0.00")
        has_error = False
        error_msg = ""
        is_complete = True

        for asm in assessments:
            res = results_map.get((student.pk, asm.pk))
            mark = res.marks_obtained if res else None
            student_results.append({"assessment": asm, "mark": mark, "result": res})
            if mark is None:
                is_complete = False
                missing_count += 1
            else:
                if mark < Decimal("0.00") or mark > asm.maximum_marks:
                    has_error = True
                    errors_count += 1
                    error_msg = f"Score exceeds max {asm.maximum_marks}"
                # Contribution = (Mark / Max Marks) * Weight
                weighted_contrib = (mark / asm.maximum_marks) * asm.weight
                total_weighted += weighted_contrib
                total_raw += mark

        total_weighted = total_weighted.quantize(Decimal("0.01"))
        band = score_to_band(total_weighted) if is_complete and not has_error else None

        if band:
            scores.append(total_weighted)
            prefix = band.letter[0] if band.letter else "F"
            if prefix in distribution:
                distribution[prefix] += 1
            else:
                distribution["F"] += 1

        existing_grade = grades_map.get(student.pk)

        rows.append({
            "student": student,
            "results": student_results,
            "total_raw": total_raw if is_complete else None,
            "total_weighted": total_weighted if is_complete else None,
            "band": band,
            "has_error": has_error,
            "error_msg": error_msg,
            "is_complete": is_complete,
            "existing_grade": existing_grade,
        })

    class_avg = (sum(scores) / len(scores)).quantize(Decimal("0.1")) if scores else None
    highest = max(scores) if scores else None
    lowest = min(scores) if scores else None

    # Calculate distribution percentages
    n_evaluated = len(scores)
    dist_pct = {
        k: (round((count / n_evaluated * 100), 1) if n_evaluated > 0 else 0)
        for k, count in distribution.items()
    }

    return {
        "assessments": assessments,
        "total_weight": total_weight,
        "roster": roster,
        "rows": rows,
        "class_avg": class_avg,
        "highest": highest,
        "lowest": lowest,
        "grades_entered": n_evaluated,
        "total_candidates": len(roster),
        "errors_count": errors_count,
        "missing_count": missing_count,
        "distribution": distribution,
        "dist_pct": dist_pct,
    }


@transaction.atomic
def sync_calculated_grades(offering, user):
    """Saves/updates calculated StudentCourseGrade records for draft evaluation."""
    data = evaluate_grade_sheet(offering)
    gs, _ = GradeSheet.objects.get_or_create(offering=offering)
    for r in data["rows"]:
        if r["band"] and r["total_weighted"] is not None:
            StudentCourseGrade.objects.update_or_create(
                offering=offering,
                student=r["student"],
                defaults={
                    "grade_sheet": gs,
                    "total_score": r["total_weighted"],
                    "letter_grade": r["band"].letter,
                    "grade_point": r["band"].grade_point,
                    "credits": offering.course.credit_hours,
                    "passed": r["band"].passed,
                }
            )
    return data


@transaction.atomic
def submit_to_hod(grade_sheet, user):
    """Step 1 -> Step 2: Lecturer validates and submits to Head of Department."""
    if grade_sheet.status != GradeSheet.Status.DRAFT:
        raise ValidationError("Only draft grade sheets can be submitted.")
    data = evaluate_grade_sheet(grade_sheet.offering)
    if data["errors_count"] > 0:
        raise ValidationError("Cannot submit with out-of-range mark validation errors.")
    if data["missing_count"] > 0:
        raise ValidationError(f"There are {data['missing_count']} missing assessment marks. Fill or zero them before submission.")
    
    sync_calculated_grades(grade_sheet.offering, user)
    grade_sheet.status = GradeSheet.Status.SUBMITTED
    grade_sheet.submitted_by = user
    grade_sheet.submitted_at = timezone.now()
    grade_sheet.save()

    audit.log("gradesheet.submit", grade_sheet, actor=user, new={"status": grade_sheet.status})
    hod = getattr(grade_sheet.offering.course.department, "head", None)
    if hod:
        notify(hod, f"Grade sheet submitted for {grade_sheet.offering.course.code}",
               url=f"/examinations/sheet/{grade_sheet.pk}/", dedupe_key=f"gs-sub-{grade_sheet.pk}")
    return grade_sheet


@transaction.atomic
def endorse_by_hod(grade_sheet, user):
    """Step 2 -> Step 3: HOD endorses and forwards to Dean."""
    if grade_sheet.status != GradeSheet.Status.SUBMITTED:
        raise ValidationError("Grade sheet is not in submitted state.")
    grade_sheet.status = GradeSheet.Status.ENDORSED
    grade_sheet.endorsed_by = user
    grade_sheet.endorsed_at = timezone.now()
    grade_sheet.save()

    audit.log("gradesheet.endorse", grade_sheet, actor=user, new={"status": grade_sheet.status})
    dean = getattr(grade_sheet.offering.course.department.faculty, "dean", None)
    if dean:
        notify(dean, f"Grade sheet endorsed for {grade_sheet.offering.course.code}",
               url=f"/examinations/sheet/{grade_sheet.pk}/", dedupe_key=f"gs-end-{grade_sheet.pk}")
    return grade_sheet


@transaction.atomic
def approve_by_dean(grade_sheet, user):
    """Step 3 -> Step 4: Dean approves and sends to Registrar for publishing."""
    if grade_sheet.status != GradeSheet.Status.ENDORSED:
        raise ValidationError("Grade sheet is not in endorsed state.")
    grade_sheet.status = GradeSheet.Status.APPROVED
    grade_sheet.approved_by = user
    grade_sheet.approved_at = timezone.now()
    grade_sheet.save()

    audit.log("gradesheet.approve", grade_sheet, actor=user, new={"status": grade_sheet.status})
    return grade_sheet


@transaction.atomic
def publish_results(grade_sheet, user):
    """
    Step 4 -> Published: Registrar finalizes and officially publishes grades to students.
    Satisfies BR-008 & BR-009: Grades become official and cannot be directly edited without amendment.
    Automatically records CourseCompletion so prerequisite checks pass!
    """
    if grade_sheet.status != GradeSheet.Status.APPROVED:
        raise ValidationError("Grade sheet must be approved by the Dean before publication.")
    
    # Finalize grades
    grade_sheet.status = GradeSheet.Status.PUBLISHED
    grade_sheet.published_by = user
    grade_sheet.published_at = timezone.now()
    grade_sheet.save()

    for scg in grade_sheet.grades.all():
        scg.is_published = True
        scg.save(update_fields=["is_published"])

        # Auto-update authoritative CourseCompletion
        CourseCompletion.objects.update_or_create(
            student=scg.student,
            course=grade_sheet.offering.course,
            semester=grade_sheet.offering.semester,
            defaults={
                "grade": scg.letter_grade,
                "passed": scg.passed,
            }
        )

        notify(
            scg.student.user,
            f"Official results published: {grade_sheet.offering.course.code}",
            body=f"Your grade for {grade_sheet.offering.course.code} is {scg.letter_grade} ({scg.total_score}%).",
            url="/examinations/my-results/",
            dedupe_key=f"pub-grade-{scg.pk}"
        )

    audit.log("gradesheet.publish", grade_sheet, actor=user, new={"status": grade_sheet.status})
    return grade_sheet


def calculate_student_gpa(student):
    """
    Calculates cumulative GPA (CGPA), term GPAs, and academic standing
    using published CourseGrades.
    Formula: GPA = Sum(Grade Points * Credits) / Sum(Credits)
    """
    published = StudentCourseGrade.objects.filter(
        student=student,
        is_published=True
    ).select_related("offering__course", "offering__semester")

    # Group by semester
    semesters_data = {}
    total_quality_points = Decimal("0.00")
    total_quality_credits = Decimal("0")
    total_earned_credits = 0

    for g in published:
        sem = g.offering.semester
        if sem not in semesters_data:
            semesters_data[sem] = {
                "semester": sem,
                "grades": [],
                "credits_attempted": 0,
                "credits_earned": 0,
                "quality_points": Decimal("0.00"),
            }
        
        cr = g.credits
        qp = g.grade_point * cr
        semesters_data[sem]["grades"].append(g)
        semesters_data[sem]["credits_attempted"] += cr
        semesters_data[sem]["quality_points"] += qp

        total_quality_points += qp
        total_quality_credits += cr

        if g.passed:
            semesters_data[sem]["credits_earned"] += cr
            total_earned_credits += cr

    # Calculate term GPAs
    terms_list = []
    for sem in sorted(semesters_data.keys(), key=lambda s: s.start_date):
        t = semesters_data[sem]
        att = t["credits_attempted"]
        t["term_gpa"] = (t["quality_points"] / Decimal(att)).quantize(Decimal("0.01")) if att > 0 else Decimal("0.00")
        terms_list.append(t)

    cgpa = (total_quality_points / total_quality_credits).quantize(Decimal("0.01")) if total_quality_credits > 0 else Decimal("0.00")

    # Determine Academic Standing
    if cgpa >= Decimal("3.75"):
        standing = "Dean's Honor List"
        standing_badge = "badge-success"
    elif cgpa >= Decimal("2.00"):
        standing = "Good Standing"
        standing_badge = "badge-info"
    elif total_quality_credits > 0:
        standing = "Academic Probation"
        standing_badge = "badge-danger"
    else:
        standing = "Not Evaluated"
        standing_badge = "badge-muted"

    return {
        "student": student,
        "terms": terms_list,
        "cgpa": cgpa,
        "total_attempted_credits": int(total_quality_credits),
        "total_earned_credits": total_earned_credits,
        "quality_points": total_quality_points,
        "standing": standing,
        "standing_badge": standing_badge,
    }


@transaction.atomic
def request_grade_amendment(course_grade, new_score, reason, requested_by):
    """Submits a formal grade amendment petition for a published grade."""
    band = score_to_band(new_score)
    if not band:
        raise ValidationError("Invalid score.")
    amendment = GradeAmendment.objects.create(
        course_grade=course_grade,
        old_score=course_grade.total_score,
        new_score=new_score,
        old_grade=course_grade.letter_grade,
        new_grade=band.letter,
        reason=reason,
        requested_by=requested_by,
        status=GradeAmendment.Status.PENDING,
    )
    audit.log("grade.amendment_requested", amendment, actor=requested_by, reason=reason)
    return amendment


@transaction.atomic
def decide_grade_amendment(amendment, approved, approved_by):
    """Approves or rejects a grade amendment petition."""
    if amendment.status != GradeAmendment.Status.PENDING:
        raise ValidationError("Amendment is not pending.")
    
    amendment.status = GradeAmendment.Status.APPROVED if approved else GradeAmendment.Status.REJECTED
    amendment.approved_by = approved_by
    amendment.decided_at = timezone.now()
    amendment.save()

    if approved:
        cg = amendment.course_grade
        band = score_to_band(amendment.new_score)
        old_vals = {"score": str(cg.total_score), "grade": cg.letter_grade}
        cg.total_score = amendment.new_score
        cg.letter_grade = amendment.new_grade
        cg.grade_point = band.grade_point
        cg.passed = band.passed
        cg.save()

        # Update CourseCompletion
        CourseCompletion.objects.update_or_create(
            student=cg.student,
            course=cg.offering.course,
            semester=cg.offering.semester,
            defaults={"grade": cg.letter_grade, "passed": cg.passed}
        )

        audit.log("grade.amendment_approved", amendment, actor=approved_by, old=old_vals,
                  new={"score": str(cg.total_score), "grade": cg.letter_grade}, reason=amendment.reason)
        notify(cg.student.user, f"Grade amendment approved for {cg.offering.course.code}",
               body=f"Your updated grade is {cg.letter_grade} ({cg.total_score}%).",
               url="/examinations/my-results/", dedupe_key=f"amend-{amendment.pk}")
    else:
        audit.log("grade.amendment_rejected", amendment, actor=approved_by)
    
    return amendment
