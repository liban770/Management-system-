from datetime import time
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone


class ActiveStatus(models.TextChoices):
    ACTIVE = "active", "Active"
    INACTIVE = "inactive", "Inactive"


class InstitutionProfile(models.Model):
    """Singleton: institution identity and configurable academic policies."""

    class Approval(models.TextChoices):
        AUTO = "auto", "Automatic approval"
        DEPARTMENT = "department", "Department approval"
        REGISTRAR = "registrar", "Registrar approval"

    class LatePolicy(models.TextChoices):
        PRESENT = "present", "Counts as attended"
        PARTIAL = "partial", "Counts as partially attended"
        ABSENT = "absent", "Counts as absent"

    class ExcusedPolicy(models.TextChoices):
        EXCLUDE = "exclude", "Excluded from eligible sessions"
        PRESENT = "present", "Counts as attended"
        ABSENT = "absent", "Counts as absent"

    name = models.CharField(max_length=160, default="UniversityOS University")
    short_name = models.CharField(max_length=30, default="UOS")
    address = models.TextField(blank=True)
    contact_email = models.EmailField(blank=True)
    phone = models.CharField(max_length=40, blank=True)
    time_zone = models.CharField(max_length=60, default="Africa/Mogadishu")
    currency = models.CharField(max_length=3, default="USD")
    language = models.CharField(max_length=5, default="en", choices=[("en", "English"), ("so", "Somali"), ("ar", "Arabic")])

    registration_approval = models.CharField(max_length=12, choices=Approval.choices, default=Approval.AUTO)
    max_credit_load = models.PositiveSmallIntegerField(default=21)
    block_registration_on_hold = models.BooleanField(
        default=False, help_text="When on, students with a financial hold cannot register.")
    working_day_start = models.TimeField(default=time(7, 0))
    working_day_end = models.TimeField(default=time(21, 0))
    min_class_minutes = models.PositiveSmallIntegerField(default=30)
    max_class_minutes = models.PositiveSmallIntegerField(default=240)
    attendance_threshold = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("75.00"))
    late_policy = models.CharField(max_length=10, choices=LatePolicy.choices, default=LatePolicy.PRESENT)
    late_partial_weight = models.DecimalField(max_digits=3, decimal_places=2, default=Decimal("0.50"))
    excused_policy = models.CharField(max_length=10, choices=ExcusedPolicy.choices, default=ExcusedPolicy.EXCLUDE)

    class Meta:
        verbose_name = "Institution profile"

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def get(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj


class Faculty(models.Model):
    name = models.CharField(max_length=160, unique=True)
    code = models.CharField(max_length=10, unique=True)
    description = models.TextField(blank=True)
    dean = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="deaned_faculties")
    status = models.CharField(max_length=10, choices=ActiveStatus.choices, default=ActiveStatus.ACTIVE)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "faculties"

    def __str__(self):
        return self.name


class Department(models.Model):
    faculty = models.ForeignKey(Faculty, on_delete=models.PROTECT, related_name="departments")
    name = models.CharField(max_length=160)
    code = models.CharField(max_length=10, unique=True)
    head = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="headed_departments")
    status = models.CharField(max_length=10, choices=ActiveStatus.choices, default=ActiveStatus.ACTIVE)

    class Meta:
        ordering = ["name"]
        constraints = [models.UniqueConstraint(fields=["faculty", "name"], name="uniq_department_name_per_faculty")]

    def __str__(self):
        return self.name


class AcademicProgram(models.Model):
    class Degree(models.TextChoices):
        DIPLOMA = "diploma", "Diploma"
        BACHELOR = "bachelor", "Bachelor"
        MASTER = "master", "Master"
        DOCTORATE = "doctorate", "Doctorate"

    department = models.ForeignKey(Department, on_delete=models.PROTECT, related_name="programs")
    name = models.CharField(max_length=160)
    code = models.CharField(max_length=12, unique=True)
    degree_type = models.CharField(max_length=10, choices=Degree.choices, default=Degree.BACHELOR)
    duration_semesters = models.PositiveSmallIntegerField(default=8)
    total_credit_requirement = models.PositiveSmallIntegerField(default=120)
    entry_requirements = models.TextField(blank=True)
    graduation_requirements = models.TextField(blank=True)
    status = models.CharField(max_length=10, choices=ActiveStatus.choices, default=ActiveStatus.ACTIVE)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.CheckConstraint(condition=models.Q(total_credit_requirement__gt=0), name="program_credits_positive"),
        ]

    def __str__(self):
        return f"{self.code} - {self.name}"

    @property
    def faculty(self):
        return self.department.faculty


class AcademicYear(models.Model):
    class Status(models.TextChoices):
        PLANNED = "planned", "Planned"
        ACTIVE = "active", "Active"
        COMPLETED = "completed", "Completed"
        ARCHIVED = "archived", "Archived"

    name = models.CharField(max_length=40, unique=True)
    start_date = models.DateField()
    end_date = models.DateField()
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PLANNED)

    class Meta:
        ordering = ["-start_date"]
        constraints = [models.CheckConstraint(condition=models.Q(end_date__gt=models.F("start_date")), name="year_end_after_start")]

    def __str__(self):
        return self.name

    def clean(self):
        if self.start_date and self.end_date and self.end_date <= self.start_date:
            raise ValidationError("End date must be after the start date.")


class Semester(models.Model):
    class Status(models.TextChoices):
        PLANNED = "planned", "Planned"
        OPEN = "open_registration", "Open for registration"
        ACTIVE = "active", "Active"
        EXAMINATION = "examination", "Examination period"
        COMPLETED = "completed", "Completed"
        ARCHIVED = "archived", "Archived"

    academic_year = models.ForeignKey(AcademicYear, on_delete=models.PROTECT, related_name="semesters")
    name = models.CharField(max_length=60)
    start_date = models.DateField()
    end_date = models.DateField()
    registration_start = models.DateField()
    registration_end = models.DateField()
    grade_deadline = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PLANNED)

    class Meta:
        ordering = ["-start_date"]
        constraints = [
            models.UniqueConstraint(fields=["academic_year", "name"], name="uniq_semester_per_year"),
            models.CheckConstraint(condition=models.Q(end_date__gt=models.F("start_date")), name="semester_end_after_start"),
            models.CheckConstraint(condition=models.Q(registration_end__gte=models.F("registration_start")), name="semester_reg_window_valid"),
        ]

    def __str__(self):
        return f"{self.academic_year} - {self.name}"

    def clean(self):
        errs = {}
        if self.start_date and self.end_date and self.end_date <= self.start_date:
            errs["end_date"] = "End date must be after the start date."
        if self.registration_start and self.registration_end and self.registration_end < self.registration_start:
            errs["registration_end"] = "Registration cannot close before it opens."
        if self.registration_end and self.end_date and self.registration_end > self.end_date:
            errs["registration_end"] = "Registration must close before the semester ends."
        ay = getattr(self, "academic_year", None) if self.academic_year_id else None
        if ay and self.start_date and self.end_date and (self.start_date < ay.start_date or self.end_date > ay.end_date):
            errs["start_date"] = "Semester dates must fall inside the academic year."
        if errs:
            raise ValidationError(errs)

    @property
    def registration_open(self):
        today = timezone.localdate()
        return (self.status in (self.Status.OPEN, self.Status.ACTIVE)
                and self.registration_start <= today <= self.registration_end)
