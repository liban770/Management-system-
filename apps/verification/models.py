from django.conf import settings
from django.db import models
from django.utils import timezone


class IssuedCredential(models.Model):
    class CredentialType(models.TextChoices):
        TRANSCRIPT = "transcript", "Official Academic Transcript"
        DEGREE = "degree", "Degree Certificate"
        ENROLLMENT = "enrollment", "Enrollment Verification"
        DEAN_LETTER = "dean_letter", "Dean's Standing Letter"

    PREFIX_MAP = {
        CredentialType.TRANSCRIPT: "TR",
        CredentialType.DEGREE: "DG",
        CredentialType.ENROLLMENT: "EV",
        CredentialType.DEAN_LETTER: "DL",
    }

    class Status(models.TextChoices):
        VERIFIED = "verified", "Verified Authentic"
        SUPERSEDED = "superseded", "Superseded (Re-issued)"
        REVOKED = "revoked", "Revoked"

    serial_number = models.CharField(max_length=40, unique=True, db_index=True)
    student = models.ForeignKey("students.Student", on_delete=models.CASCADE, related_name="issued_credentials")
    credential_type = models.CharField(
        max_length=20, choices=CredentialType.choices, default=CredentialType.TRANSCRIPT, db_index=True
    )
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.VERIFIED, db_index=True)
    title = models.CharField(max_length=200)
    recipient_name = models.CharField(
        max_length=200,
        blank=True,
        help_text="Authorized third-party recipient (e.g. Graduate Admissions, Employer, WES).",
    )
    document_hash = models.CharField(max_length=64, unique=True, db_index=True)
    merkle_root = models.CharField(max_length=64)
    block_number = models.PositiveIntegerField(default=892100)
    signing_key_id = models.CharField(max_length=60, default="#REG-HSM-9921-A (FIPS 140-3)")
    signer_public_key = models.CharField(
        max_length=64, default="7A8109D3E421FD4098CA30E178C1B9A9F471E4CB9812738910EB712C9A4F8102"
    )
    payload_snapshot = models.JSONField(default=dict, blank=True)

    issued_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="issued_credentials"
    )
    issued_at = models.DateTimeField(default=timezone.now)
    ferpa_consent_at = models.DateTimeField(null=True, blank=True)

    superseded_by = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.SET_NULL, related_name="supersedes"
    )
    revoked_at = models.DateTimeField(null=True, blank=True)
    revoked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    revocation_reason = models.TextField(blank=True)

    class Meta:
        ordering = ["-issued_at", "-id"]

    def __str__(self):
        return f"{self.serial_number} ({self.student.student_number} — {self.get_credential_type_display()})"

    @property
    def is_valid(self):
        return self.status == self.Status.VERIFIED

    @property
    def short_hash(self):
        return f"0x{self.document_hash[:12].lower()}...{self.document_hash[-8:].lower()}"

    @property
    def short_merkle_root(self):
        return f"0x{self.merkle_root[:8].lower()}...{self.merkle_root[-10:].lower()}"


class VerificationEvent(models.Model):
    """Append-only FERPA 34 CFR §99.32 disclosure & verification journal."""

    class RequesterCategory(models.TextChoices):
        EMPLOYER = "employer", "Employer Checks"
        GRADUATE_PORTAL = "graduate_portal", "Graduate Portals"
        FOREIGN_EVALUATOR = "foreign_evaluator", "Foreign Evaluators"
        PUBLIC = "public", "Public Registry"
        INTERNAL = "internal", "Internal Registrar"

    class Method(models.TextChoices):
        PUBLIC_REGISTRY = "public_registry", "Public Registry Query"
        API_GATEWAY = "api_gateway", "API Gateway Direct"
        QR_SCAN = "qr_scan", "QR Scan Physical"
        STAFF_PORTAL = "staff_portal", "Registrar Workstation"

    class ResultStatus(models.TextChoices):
        VERIFIED = "verified", "Verified Authentic"
        SUPERSEDED = "superseded", "Superseded (Re-issued)"
        REVOKED = "revoked", "Revoked Credential"
        TAMPERED = "tampered", "Mismatched Hash (Altered)"
        NOT_FOUND = "not_found", "Unrecognized Identifier"

    credential = models.ForeignKey(
        IssuedCredential, null=True, blank=True, on_delete=models.SET_NULL, related_name="verification_events"
    )
    queried_identifier = models.CharField(max_length=160, db_index=True)
    subject_label = models.CharField(max_length=160, blank=True)
    requester_name = models.CharField(max_length=160, default="Public Registry Visitor")
    requester_detail = models.CharField(max_length=160, blank=True)
    requester_category = models.CharField(
        max_length=30, choices=RequesterCategory.choices, default=RequesterCategory.PUBLIC, db_index=True
    )
    method = models.CharField(max_length=30, choices=Method.choices, default=Method.PUBLIC_REGISTRY)
    result_status = models.CharField(max_length=20, choices=ResultStatus.choices, db_index=True)
    ip_address = models.CharField(max_length=64, blank=True, default="127.0.0.1")
    verified_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def save(self, *args, **kwargs):
        if self.pk is not None:
            raise RuntimeError("VerificationEvent entries are immutable under FERPA 34 CFR §99.32.")
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.queried_identifier} -> {self.result_status} ({self.created_at:%Y-%m-%d %H:%M})"
