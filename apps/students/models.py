from django.conf import settings
from django.db import models


class Student(models.Model):
    class Status(models.TextChoices):
        ENROLLED = "enrolled", "Enrolled"
        ACTIVE = "active", "Active"
        ON_LEAVE = "on_leave", "On leave"
        SUSPENDED = "suspended", "Suspended"
        WITHDRAWN = "withdrawn", "Withdrawn"
        GRADUATED = "graduated", "Graduated"
        EXPELLED = "expelled", "Expelled"

    # Which status changes are permitted. Preserves the distinction between leave/suspension/withdrawal/graduation.
    TRANSITIONS = {
        "enrolled": ["active", "withdrawn"],
        "active": ["on_leave", "suspended", "withdrawn", "graduated", "expelled"],
        "on_leave": ["active", "withdrawn"],
        "suspended": ["active", "withdrawn", "expelled"],
        "withdrawn": [], "graduated": [], "expelled": [],
    }
    REGISTRATION_ELIGIBLE = ("enrolled", "active")

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="student_profile")
    student_number = models.CharField(max_length=20, unique=True)
    program = models.ForeignKey("institutions.AcademicProgram", on_delete=models.PROTECT, related_name="students")
    curriculum = models.ForeignKey("academics.Curriculum", null=True, blank=True, on_delete=models.PROTECT, related_name="students")
    intake = models.ForeignKey("institutions.Semester", null=True, blank=True, on_delete=models.SET_NULL, related_name="intake_students")
    admission_date = models.DateField()
    enrollment_status = models.CharField(max_length=12, choices=Status.choices, default=Status.ENROLLED, db_index=True)
    current_academic_level = models.PositiveSmallIntegerField(default=1)
    date_of_birth = models.DateField(null=True, blank=True)
    phone = models.CharField(max_length=40, blank=True)
    address = models.TextField(blank=True)
    emergency_contact = models.CharField(max_length=200, blank=True)
    financial_hold = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["student_number"]

    def __str__(self):
        return f"{self.student_number} - {self.user.full_name}"

    @property
    def can_register(self):
        return self.enrollment_status in self.REGISTRATION_ELIGIBLE

    @property
    def full_name(self):
        return self.user.full_name


class StudentStatusHistory(models.Model):
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name="status_history")
    from_status = models.CharField(max_length=12, blank=True)
    to_status = models.CharField(max_length=12)
    reason = models.TextField(blank=True)
    changed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    changed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-changed_at", "-id"]


class Enrollment(models.Model):
    """Per-semester enrollment record. A student accumulates one row per semester (historical)."""

    class Status(models.TextChoices):
        ENROLLED = "enrolled", "Enrolled"
        COMPLETED = "completed", "Completed"
        WITHDRAWN = "withdrawn", "Withdrawn"

    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name="enrollments")
    academic_year = models.ForeignKey("institutions.AcademicYear", on_delete=models.PROTECT)
    semester = models.ForeignKey("institutions.Semester", on_delete=models.PROTECT)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.ENROLLED)
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["student", "semester"], name="uniq_student_semester_enrollment")]


class CourseCompletion(models.Model):
    """Authoritative record of courses the student has passed/failed (feeds prerequisite checks)."""

    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name="completions")
    course = models.ForeignKey("academics.Course", on_delete=models.PROTECT)
    semester = models.ForeignKey("institutions.Semester", null=True, blank=True, on_delete=models.SET_NULL)
    grade = models.CharField(max_length=3, blank=True)
    passed = models.BooleanField(default=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["student", "course", "semester"], name="uniq_completion")]


def student_document_path(instance, filename):
    return f"students/{instance.student_id}/{filename}"


class StudentDocument(models.Model):
    class Kind(models.TextChoices):
        CERTIFICATE = "certificate", "Previous academic certificate"
        ID = "id", "Identification document"
        ADMISSION_LETTER = "admission_letter", "Admission letter"
        EXCUSE = "excuse", "Approved excuse letter"
        OTHER = "other", "Other"

    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name="documents")
    document_type = models.CharField(max_length=20, choices=Kind.choices, default=Kind.OTHER)
    file = models.FileField(upload_to=student_document_path)
    verification_status = models.CharField(max_length=10, default="pending",
                                           choices=[("pending", "Pending"), ("verified", "Verified"), ("rejected", "Rejected")])
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-uploaded_at"]
