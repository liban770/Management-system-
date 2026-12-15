from decimal import Decimal
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models


class GradingBand(models.Model):
    """Configurable grading scale (e.g. A=90-100, 4.0 GP)."""
    letter = models.CharField(max_length=5, unique=True)
    min_score = models.DecimalField(max_digits=5, decimal_places=2)
    max_score = models.DecimalField(max_digits=5, decimal_places=2)
    grade_point = models.DecimalField(max_digits=3, decimal_places=2)
    passed = models.BooleanField(default=True)
    display_order = models.PositiveSmallIntegerField(default=1)

    class Meta:
        ordering = ["display_order", "-min_score"]

    def __str__(self):
        return f"{self.letter} ({self.min_score}-{self.max_score}%) - {self.grade_point} GP"


class Assessment(models.Model):
    class Type(models.TextChoices):
        QUIZ = "quiz", "Continuous Quiz"
        ASSIGNMENT = "assignment", "Assignment"
        MIDTERM = "midterm", "Midterm Examination"
        FINAL = "final", "Final Examination"
        PRACTICAL = "practical", "Lab / Practical"
        PROJECT = "project", "Term Project"

    offering = models.ForeignKey("academics.CourseOffering", on_delete=models.CASCADE, related_name="assessments")
    title = models.CharField(max_length=100)
    assessment_type = models.CharField(max_length=15, choices=Type.choices, default=Type.FINAL)
    maximum_marks = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("100.00"))
    weight = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("100.00"),
                                 help_text="Percentage contribution (e.g. 50.00 for 50%)")
    deadline = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["offering", "created_at"]
        constraints = [
            models.CheckConstraint(condition=models.Q(maximum_marks__gt=0), name="assessment_max_marks_positive"),
            models.CheckConstraint(condition=models.Q(weight__gt=0) & models.Q(weight__lte=100), name="assessment_weight_valid"),
        ]

    def __str__(self):
        return f"{self.offering.course.code} - {self.title} ({self.weight}%)"


class AssessmentResult(models.Model):
    assessment = models.ForeignKey(Assessment, on_delete=models.CASCADE, related_name="results")
    student = models.ForeignKey("students.Student", on_delete=models.CASCADE, related_name="assessment_results")
    marks_obtained = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    entered_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["assessment", "student"], name="uniq_student_assessment"),
        ]

    def __str__(self):
        return f"{self.student.student_number} - {self.assessment.title}: {self.marks_obtained}"


class GradeSheet(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "1. Draft & Validation"
        SUBMITTED = "submitted", "2. Dept Head Endorsement"
        ENDORSED = "endorsed", "3. Dean Approval"
        APPROVED = "approved", "4. Registrar Publishing"
        PUBLISHED = "published", "Published"

    offering = models.OneToOneField("academics.CourseOffering", on_delete=models.CASCADE, related_name="grade_sheet")
    status = models.CharField(max_length=15, choices=Status.choices, default=Status.DRAFT, db_index=True)
    submitted_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    submitted_at = models.DateTimeField(null=True, blank=True)
    endorsed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    endorsed_at = models.DateTimeField(null=True, blank=True)
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    approved_at = models.DateTimeField(null=True, blank=True)
    published_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    published_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-id"]

    def __str__(self):
        return f"GradeSheet: {self.offering} ({self.get_status_display()})"


class StudentCourseGrade(models.Model):
    """Consolidated official grade record for a student in a course offering."""
    grade_sheet = models.ForeignKey(GradeSheet, on_delete=models.CASCADE, related_name="grades")
    student = models.ForeignKey("students.Student", on_delete=models.CASCADE, related_name="course_grades")
    offering = models.ForeignKey("academics.CourseOffering", on_delete=models.CASCADE, related_name="course_grades")
    total_score = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    letter_grade = models.CharField(max_length=5, blank=True)
    grade_point = models.DecimalField(max_digits=3, decimal_places=2, default=Decimal("0.00"))
    credits = models.PositiveSmallIntegerField(default=3)
    passed = models.BooleanField(default=False)
    is_published = models.BooleanField(default=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["student__student_number"]
        constraints = [
            models.UniqueConstraint(fields=["offering", "student"], name="uniq_student_offering_grade"),
        ]

    def __str__(self):
        return f"{self.student.student_number} - {self.offering.course.code}: {self.letter_grade} ({self.total_score})"


class GradeAmendment(models.Model):
    """Immutable grade amendment workflow for published results (BR-009)."""
    class Status(models.TextChoices):
        PENDING = "pending", "Pending Approval"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    course_grade = models.ForeignKey(StudentCourseGrade, on_delete=models.CASCADE, related_name="amendments")
    old_score = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    new_score = models.DecimalField(max_digits=5, decimal_places=2)
    old_grade = models.CharField(max_length=5)
    new_grade = models.CharField(max_length=5)
    reason = models.TextField()
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    created_at = models.DateTimeField(auto_now_add=True)
    decided_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Amendment {self.course_grade}: {self.old_grade} -> {self.new_grade}"
