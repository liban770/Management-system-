from django.conf import settings
from django.db import models


class Course(models.Model):
    class Type(models.TextChoices):
        CORE = "core", "Core"
        ELECTIVE = "elective", "Elective"
        GENERAL = "general", "General education"
        PRACTICAL = "practical", "Practical / laboratory"
        PROJECT = "project", "Internship / project"

    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        INACTIVE = "inactive", "Inactive"

    department = models.ForeignKey("institutions.Department", on_delete=models.PROTECT, related_name="courses")
    code = models.CharField(max_length=15, unique=True)
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    credit_hours = models.PositiveSmallIntegerField(default=3)
    level = models.PositiveSmallIntegerField(default=100, help_text="e.g. 100, 200, 300")
    course_type = models.CharField(max_length=10, choices=Type.choices, default=Type.CORE)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.ACTIVE)
    prerequisites = models.ManyToManyField("self", through="CoursePrerequisite", symmetrical=False,
                                           through_fields=("course", "prerequisite"), related_name="required_for", blank=True)

    class Meta:
        ordering = ["code"]
        constraints = [models.CheckConstraint(condition=models.Q(credit_hours__gt=0), name="course_credits_positive")]

    def __str__(self):
        return f"{self.code} - {self.title}"


class CoursePrerequisite(models.Model):
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="prerequisite_links")
    prerequisite = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="dependent_links")

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["course", "prerequisite"], name="uniq_course_prerequisite"),
            models.CheckConstraint(condition=~models.Q(course=models.F("prerequisite")), name="no_self_prerequisite"),
        ]


class Curriculum(models.Model):
    """A versioned list of courses for a program. Students are pinned to the version they enrolled under."""

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        ACTIVE = "active", "Active"
        RETIRED = "retired", "Retired"

    program = models.ForeignKey("institutions.AcademicProgram", on_delete=models.PROTECT, related_name="curricula")
    version = models.CharField(max_length=20, default="v1")
    effective_for_cohort = models.ForeignKey("institutions.AcademicYear", null=True, blank=True, on_delete=models.SET_NULL,
                                             help_text="First intake year this version applies to.")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT)

    class Meta:
        ordering = ["program", "-version"]
        verbose_name_plural = "curricula"
        constraints = [models.UniqueConstraint(fields=["program", "version"], name="uniq_curriculum_version")]

    def __str__(self):
        return f"{self.program.code} {self.version}"

    @property
    def total_credits(self):
        return sum(cc.course.credit_hours for cc in self.courses.select_related("course") if cc.required)


class CurriculumCourse(models.Model):
    curriculum = models.ForeignKey(Curriculum, on_delete=models.CASCADE, related_name="courses")
    course = models.ForeignKey(Course, on_delete=models.PROTECT)
    recommended_semester = models.PositiveSmallIntegerField(default=1)
    course_type = models.CharField(max_length=10, choices=Course.Type.choices, default=Course.Type.CORE)
    required = models.BooleanField(default=True)

    class Meta:
        ordering = ["recommended_semester", "course__code"]
        constraints = [models.UniqueConstraint(fields=["curriculum", "course"], name="uniq_course_in_curriculum")]


class CourseOffering(models.Model):
    class Status(models.TextChoices):
        PLANNED = "planned", "Planned"
        OPEN = "open", "Open"
        CLOSED = "closed", "Closed"
        CANCELLED = "cancelled", "Cancelled"

    course = models.ForeignKey(Course, on_delete=models.PROTECT, related_name="offerings")
    semester = models.ForeignKey("institutions.Semester", on_delete=models.PROTECT, related_name="offerings")
    lecturer = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="taught_offerings")
    class_group = models.CharField(max_length=30, default="A")
    capacity = models.PositiveSmallIntegerField(default=40)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.OPEN)

    class Meta:
        ordering = ["semester", "course__code", "class_group"]
        constraints = [
            models.UniqueConstraint(fields=["course", "semester", "class_group"], name="uniq_offering"),
            models.CheckConstraint(condition=models.Q(capacity__gt=0), name="offering_capacity_positive"),
        ]

    def __str__(self):
        return f"{self.course.code} ({self.class_group}) - {self.semester}"

    @property
    def department(self):
        return self.course.department
