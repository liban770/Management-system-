from django.conf import settings
from django.db import models
from django.utils import timezone


class Applicant(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        SUBMITTED = "submitted", "Submitted"
        UNDER_REVIEW = "under_review", "Under review"
        INFO_REQUIRED = "info_required", "Additional information required"
        ELIGIBLE = "eligible", "Eligible for admission"
        ACCEPTED = "accepted", "Accepted"
        REJECTED = "rejected", "Rejected"
        WAITLISTED = "waitlisted", "Waitlisted"
        WITHDRAWN = "withdrawn", "Withdrawn"
        ENROLLED = "enrolled", "Enrolled"

    # Permitted workflow transitions (university may customise by editing this map).
    TRANSITIONS = {
        "draft": ["submitted", "withdrawn"],
        "submitted": ["under_review", "withdrawn"],
        "under_review": ["info_required", "eligible", "rejected", "waitlisted", "withdrawn"],
        "info_required": ["under_review", "withdrawn"],
        "eligible": ["accepted", "rejected", "waitlisted", "withdrawn"],
        "waitlisted": ["eligible", "accepted", "rejected", "withdrawn"],
        "accepted": ["enrolled", "withdrawn"],
        "rejected": [], "withdrawn": [], "enrolled": [],
    }
    DECISION_STATES = ("accepted", "rejected", "waitlisted")

    application_number = models.CharField(max_length=20, unique=True, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="applications")
    full_name = models.CharField(max_length=200)
    date_of_birth = models.DateField(null=True, blank=True)
    gender = models.CharField(max_length=10, blank=True, choices=[("female", "Female"), ("male", "Male"), ("other", "Other")])
    email = models.EmailField()
    phone = models.CharField(max_length=40, blank=True)
    address = models.TextField(blank=True)
    previous_education = models.TextField(blank=True)
    desired_program = models.ForeignKey("institutions.AcademicProgram", on_delete=models.PROTECT, related_name="applicants")
    intake = models.ForeignKey("institutions.Semester", on_delete=models.PROTECT, related_name="applicants")
    status = models.CharField(max_length=14, choices=Status.choices, default=Status.SUBMITTED, db_index=True)
    submitted_at = models.DateTimeField(null=True, blank=True)
    assigned_reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="reviews")
    documents_verified = models.BooleanField(default=False)
    reviewer_notes = models.TextField(blank=True)
    decision_reason = models.TextField(blank=True)
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="decisions")
    decided_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.application_number} - {self.full_name}"

    def save(self, *args, **kwargs):
        if not self.application_number:
            self.application_number = self.next_number()
        super().save(*args, **kwargs)

    @classmethod
    def next_number(cls):
        year = timezone.now().year
        prefix = f"APP-{year}-"
        last = cls.objects.filter(application_number__startswith=prefix).order_by("-application_number").first()
        seq = int(last.application_number.split("-")[-1]) + 1 if last else 1
        return f"{prefix}{seq:05d}"

    @property
    def allowed_next(self):
        return [(v, self.Status(v).label) for v in self.TRANSITIONS.get(self.status, [])
                if v != "enrolled"]  # enrolment is its own explicit action


class ApplicationHistory(models.Model):
    applicant = models.ForeignKey(Applicant, on_delete=models.CASCADE, related_name="history")
    from_status = models.CharField(max_length=14, blank=True)
    to_status = models.CharField(max_length=14)
    reason = models.TextField(blank=True)
    changed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    changed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-changed_at", "-id"]
