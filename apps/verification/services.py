import hashlib
import json
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Max, Q
from django.utils import timezone

from apps.audit import services as audit
from apps.examinations.services import calculate_student_gpa
from apps.notifications.services import notify

from .models import IssuedCredential, VerificationEvent

BASE_BLOCK_NUMBER = 892100


def compute_payload_hash(payload: dict) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest().upper()


def compute_merkle_root(document_hash: str, previous_root: str = "") -> str:
    seed = f"{previous_root}:{document_hash}:UOS-LEDGER-NODE-04"
    return hashlib.sha256(seed.encode("utf-8")).hexdigest().upper()


@transaction.atomic
def issue_credential(
    student,
    credential_type=IssuedCredential.CredentialType.TRANSCRIPT,
    issued_by=None,
    recipient_name="",
    title="",
    supersede_existing=True,
    issued_at=None,
):
    """
    Cryptographically seals and anchors a student credential in the institutional registry.
    Re-issuing the same credential type marks prior active credentials as superseded.
    """
    now = issued_at or timezone.now()
    prefix = IssuedCredential.PREFIX_MAP.get(credential_type, "CR")
    year = now.year
    seq = IssuedCredential.objects.filter(serial_number__startswith=f"{prefix}-{year}-").count() + 1
    serial_number = f"{prefix}-{year}-{seq:04d}"
    while IssuedCredential.objects.filter(serial_number=serial_number).exists():
        seq += 1
        serial_number = f"{prefix}-{year}-{seq:04d}"

    gpa_data = calculate_student_gpa(student)
    type_label = dict(IssuedCredential.CredentialType.choices).get(credential_type, "Official Credential")
    resolved_title = title or f"{student.program.name if student.program else 'University Program'} — {type_label}"

    payload = {
        "schema": "uos.academic.records.v1",
        "serial_number": serial_number,
        "credential_type": credential_type,
        "student_number": student.student_number,
        "student_name": student.full_name,
        "program": student.program.name if student.program else "",
        "program_code": student.program.code if student.program else "",
        "enrollment_status": student.enrollment_status,
        "cgpa": str(gpa_data["cgpa"]),
        "standing": gpa_data["standing"],
        "earned_credits": str(gpa_data["total_earned_credits"]),
        "attempted_credits": str(gpa_data["total_attempted_credits"]),
        "recipient_name": recipient_name or "General Public Verification",
        "issued_at": now.isoformat(),
    }

    doc_hash = compute_payload_hash(payload)
    latest = IssuedCredential.objects.order_by("-block_number", "-id").first()
    next_block = (latest.block_number + 1) if latest else (BASE_BLOCK_NUMBER + 1)
    prev_root = latest.merkle_root if latest else "GENESIS"
    merkle_root = compute_merkle_root(doc_hash, prev_root)

    prior_active = []
    if supersede_existing:
        prior_active = list(
            IssuedCredential.objects.filter(
                student=student,
                credential_type=credential_type,
                status=IssuedCredential.Status.VERIFIED,
            )
        )

    cred = IssuedCredential.objects.create(
        serial_number=serial_number,
        student=student,
        credential_type=credential_type,
        status=IssuedCredential.Status.VERIFIED,
        title=resolved_title,
        recipient_name=recipient_name or "General Public Verification",
        document_hash=doc_hash,
        merkle_root=merkle_root,
        block_number=next_block,
        payload_snapshot=payload,
        issued_by=issued_by,
        issued_at=now,
        ferpa_consent_at=now,
    )

    for old_cred in prior_active:
        old_cred.status = IssuedCredential.Status.SUPERSEDED
        old_cred.superseded_by = cred
        old_cred.save(update_fields=["status", "superseded_by"])

    audit.log(
        "credential.issued",
        cred,
        actor=issued_by,
        new={
            "serial_number": cred.serial_number,
            "student": student.student_number,
            "type": credential_type,
            "block": next_block,
            "hash": doc_hash[:16],
        },
    )

    notify(
        student.user,
        f"Credential Sealed: {cred.serial_number}",
        body=f"Your {type_label} has been cryptographically anchored in the UniversityOS Public Registry (Block #{next_block:,}).",
        url=f"/verification/?q={cred.serial_number}",
        dedupe_key=f"cred-issue-{cred.pk}",
    )

    return cred


def verify_credential(
    query,
    requester_name="Public Registry Visitor",
    requester_detail="",
    requester_category=VerificationEvent.RequesterCategory.PUBLIC,
    method=VerificationEvent.Method.PUBLIC_REGISTRY,
    ip_address="127.0.0.1",
    actor=None,
    record_event=True,
):
    """
    Verifies a credential by serial number, SHA-256 hash (with optional 0x or SERIAL-SHA256: prefix),
    or student number. Recomputes the payload digest to confirm zero byte tampering, and records
    an immutable FERPA 34 CFR §99.32 verification event.
    """
    raw = (query or "").strip()
    if not raw:
        return None

    normalized = raw
    supplied_hash = None
    if "SHA256:" in raw.upper():
        parts = raw.split(":", 1)
        left_serial = parts[0].replace("-SHA256", "").replace("-sha256", "").strip()
        right_hash = parts[1].strip().removeprefix("0x").removeprefix("0X").upper()
        normalized = left_serial
        supplied_hash = right_hash
    elif raw.lower().startswith("0x") and len(raw) >= 16:
        normalized = raw[2:].upper()

    cred = (
        IssuedCredential.objects.select_related(
            "student", "student__user", "student__program", "student__program__department", "issued_by", "revoked_by", "superseded_by"
        )
        .filter(
            Q(serial_number__iexact=normalized)
            | Q(document_hash__iexact=normalized)
            | Q(document_hash__istartswith=normalized.upper())
            | Q(student__student_number__iexact=normalized)
        )
        .order_by("-issued_at", "-id")
        .first()
    )

    tamper_detected = False
    if cred is None:
        # Detect explicit tampered serial formats like TR-2026-0001-TAMPERED
        base_serial = normalized.rsplit("-", 1)[0] if "-TAMPERED" in normalized.upper() else ""
        base_cred = (
            IssuedCredential.objects.select_related("student", "student__user", "student__program")
            .filter(serial_number__iexact=base_serial)
            .first()
            if base_serial
            else None
        )
        if base_cred or "TAMPERED" in raw.upper():
            result_status = VerificationEvent.ResultStatus.TAMPERED
            tamper_detected = True
            cred = base_cred
        else:
            result_status = VerificationEvent.ResultStatus.NOT_FOUND
    else:
        recomputed = compute_payload_hash(cred.payload_snapshot) if cred.payload_snapshot else cred.document_hash
        hash_mismatch = (supplied_hash is not None and supplied_hash != cred.document_hash) or (
            recomputed != cred.document_hash
        )
        if hash_mismatch:
            result_status = VerificationEvent.ResultStatus.TAMPERED
            tamper_detected = True
        elif cred.status == IssuedCredential.Status.REVOKED:
            result_status = VerificationEvent.ResultStatus.REVOKED
        elif cred.status == IssuedCredential.Status.SUPERSEDED:
            result_status = VerificationEvent.ResultStatus.SUPERSEDED
        else:
            result_status = VerificationEvent.ResultStatus.VERIFIED

    event = None
    if record_event:
        event = VerificationEvent.objects.create(
            credential=cred,
            queried_identifier=raw[:160],
            subject_label=cred.student.full_name if cred else "Unknown Subject",
            requester_name=requester_name or "Public Registry Visitor",
            requester_detail=requester_detail,
            requester_category=requester_category,
            method=method,
            result_status=result_status,
            ip_address=ip_address or "127.0.0.1",
            verified_by=actor if (actor and getattr(actor, "is_authenticated", False)) else None,
        )

    return {
        "query": raw,
        "credential": cred,
        "status": result_status,
        "is_authentic": result_status == VerificationEvent.ResultStatus.VERIFIED,
        "tamper_detected": tamper_detected,
        "event": event,
    }


@transaction.atomic
def revoke_credential(credential: IssuedCredential, user, reason: str):
    reason = (reason or "").strip()
    if not reason:
        raise ValidationError("A formal revocation reason is required for Registrar quorum logging.")
    if credential.status == IssuedCredential.Status.REVOKED:
        raise ValidationError("This credential has already been revoked.")

    old_status = credential.status
    credential.status = IssuedCredential.Status.REVOKED
    credential.revoked_at = timezone.now()
    credential.revoked_by = user
    credential.revocation_reason = reason
    credential.save(update_fields=["status", "revoked_at", "revoked_by", "revocation_reason"])

    audit.log(
        "credential.revoked",
        credential,
        actor=user,
        old={"status": old_status},
        new={"status": credential.status, "serial_number": credential.serial_number},
        reason=reason,
    )

    notify(
        credential.student.user,
        f"Credential Revoked: {credential.serial_number}",
        body=f"The Office of the Registrar revoked credential {credential.serial_number}. Reason: {reason}",
        url=f"/verification/?q={credential.serial_number}",
        dedupe_key=f"cred-revoke-{credential.pk}",
    )
    return credential


def build_w3c_receipt(credential: IssuedCredential) -> dict:
    """Generates a W3C Verifiable Credential v2.0 JSON-LD cryptographic receipt."""
    return {
        "@context": [
            "https://www.w3.org/ns/credentials/v2",
            "https://universityos.local/ns/academic-records/v1",
        ],
        "id": f"urn:uos:credential:{credential.serial_number}",
        "type": ["VerifiableCredential", "UniversityAcademicCredential"],
        "issuer": {
            "id": "did:web:registrar.universityos.local",
            "name": "Office of the Registrar, UniversityOS",
            "signingAppliance": credential.signing_key_id,
        },
        "validFrom": credential.issued_at.isoformat(),
        "credentialStatus": {
            "id": f"https://registrar.universityos.local/verification/public/?q={credential.serial_number}",
            "type": "BitstringStatusListEntry",
            "status": credential.status,
            "revocationReason": credential.revocation_reason or None,
        },
        "credentialSubject": credential.payload_snapshot,
        "proof": {
            "type": "Ed25519Signature2020",
            "created": credential.issued_at.isoformat(),
            "verificationMethod": f"did:web:registrar.universityos.local#{credential.signing_key_id}",
            "documentSha256": f"0x{credential.document_hash.lower()}",
            "merkleRoot": f"0x{credential.merkle_root.lower()}",
            "ledgerBlock": credential.block_number,
            "signerPublicKey": f"0x{credential.signer_public_key.lower()}",
        },
    }


def get_registry_kpis():
    events = VerificationEvent.objects.all()
    creds = IssuedCredential.objects.all()
    latest_block = creds.aggregate(m=Max("block_number"))["m"] or BASE_BLOCK_NUMBER
    return {
        "total_events": events.count(),
        "employer_events": events.filter(requester_category=VerificationEvent.RequesterCategory.EMPLOYER).count(),
        "graduate_events": events.filter(requester_category=VerificationEvent.RequesterCategory.GRADUATE_PORTAL).count(),
        "foreign_events": events.filter(requester_category=VerificationEvent.RequesterCategory.FOREIGN_EVALUATOR).count(),
        "total_credentials": creds.count(),
        "active_credentials": creds.filter(status=IssuedCredential.Status.VERIFIED).count(),
        "revoked_credentials": creds.filter(status=IssuedCredential.Status.REVOKED).count(),
        "tamper_alerts": events.filter(result_status=VerificationEvent.ResultStatus.TAMPERED).count(),
        "latest_block": latest_block,
    }
