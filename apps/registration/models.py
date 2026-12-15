from django.conf import settings
from django.db import models
from django.db.models import Q


class CourseRegistration(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending approval"
        REGISTERED = "registered", "Registered"
        REJECTED = "rejected", "Rejected"
        DROPPED = "dropped", "Dropped"

    ACTIVE_STATES = ("pending", "registered")

    student = models.ForeignKey("students.Student", on_delete=models.CASCADE, related_name="registrations")
    offering = models.ForeignKey("academics.CourseOffering", on_delete=models.PROTECT, related_name="registrations")
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.REGISTERED, db_index=True)
    approval_level = models.CharField(max_length=12, blank=True)
    registered_at = models.DateTimeField(auto_now_add=True)
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    dropped_at = models.DateTimeField(null=True, blank=True)
    override_reason = models.TextField(blank=True)

    class Meta:
        ordering = ["-registered_at"]
        constraints = [
            # A student can hold only one live registration per offering; dropped rows stay as history.
            models.UniqueConstraint(fields=["student", "offering"], condition=Q(status__in=["pending", "registered"]),
                                    name="uniq_active_registration"),
        ]

    def __str__(self):
        return f"{self.student.student_number} -> {self.offering}"


class RegistrationLog(models.Model):
    """Add/drop history: nothing is ever physically deleted."""

    registration = models.ForeignKey(CourseRegistration, on_delete=models.CASCADE, related_name="logs")
    action = models.CharField(max_length=20)
    note = models.TextField(blank=True)
    by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-at", "-id"]
