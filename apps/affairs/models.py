from decimal import Decimal
from django.conf import settings
from django.db import models
from django.utils import timezone


class AffairsCase(models.Model):
    class Category(models.TextChoices):
        WELFARE = "welfare", "Welfare & Hardship"
        ACADEMIC = "academic", "Academic Grievances"
        HOUSING = "housing", "Housing & Res Life"
        CONDUCT = "conduct", "Conduct & Disciplinary"
        HEALTH = "health", "Health & Accessibility"
        GENERAL = "general", "General Student Service"

    class Priority(models.TextChoices):
        P1 = "p1", "P1 - Critical / Emergency"
        P2 = "p2", "P2 - High Priority"
        P3 = "p3", "P3 - Standard Priority"
        P4 = "p4", "P4 - Low Priority"

    class Status(models.TextChoices):
        SUBMITTED = "submitted", "Submitted / Triage"
        UNDER_REVIEW = "under_review", "Under Review"
        INFO_REQUIRED = "info_required", "Information Required"
        HEARING = "hearing", "Hearing Scheduled"
        ACTION_REQUIRED = "action_required", "Action Required"
        RESOLVED = "resolved", "Resolved"
        CLOSED = "closed", "Closed"

    case_number = models.CharField(max_length=30, unique=True, db_index=True)
    student = models.ForeignKey("students.Student", on_delete=models.CASCADE, related_name="affairs_cases")
    category = models.CharField(max_length=20, choices=Category.choices, default=Category.WELFARE, db_index=True)
    priority = models.CharField(max_length=10, choices=Priority.choices, default=Priority.P3, db_index=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.SUBMITTED, db_index=True)

    subject = models.CharField(max_length=200)
    description = models.TextField()
    requested_relief = models.CharField(max_length=250, blank=True, help_text="e.g. Micro-grant of $450, medical absence excuse, etc.")
    grant_amount_approved = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)

    assigned_to = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="assigned_affairs_cases")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    hearing_date = models.DateTimeField(null=True, blank=True)
    hearing_location = models.CharField(max_length=150, blank=True)

    resolution_summary = models.TextField(blank=True)
    resolved_at = models.DateTimeField(null=True, blank=True)
    resolved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.case_number}: {self.subject} ({self.student.student_number})"

    @property
    def is_active(self):
        return self.status not in [self.Status.RESOLVED, self.Status.CLOSED]

    @property
    def is_urgent(self):
        return self.priority in [self.Priority.P1, self.Priority.P2]


class CaseNote(models.Model):
    class NoteType(models.TextChoices):
        INTERNAL = "internal", "Internal Officer Note"
        STUDENT_COMMUNICATION = "student_communication", "Communication with Student"
        DECISION = "decision", "Formal Determination / Ruling"
        HEARING_SUMMARY = "hearing_summary", "Hearing Proceeding Summary"

    case = models.ForeignKey(AffairsCase, on_delete=models.CASCADE, related_name="notes")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    note_type = models.CharField(max_length=30, choices=NoteType.choices, default=NoteType.INTERNAL)
    content = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]

    def __str__(self):
        return f"{self.get_note_type_display()} by {self.author} on {self.created_at:%Y-%m-%d}"
