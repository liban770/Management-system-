import csv
import json
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.accounts import roles as R
from apps.audit import services as audit

from .forms import IssueCredentialForm, PublicVerifyForm
from .models import IssuedCredential, VerificationEvent
from .services import (
    build_w3c_receipt,
    get_registry_kpis,
    issue_credential,
    revoke_credential,
    verify_credential,
)

REGISTRY_STAFF = (R.REGISTRAR, R.UNI_ADMIN, R.SUPER_ADMIN, R.DEAN, R.HOD)
ISSUERS = (R.REGISTRAR, R.UNI_ADMIN, R.SUPER_ADMIN)


def _client_ip(request):
    xff = request.META.get("HTTP_X_FORWARDED_FOR")
    if xff:
        return xff.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR", "127.0.0.1")


@login_required
def registry_ledger_view(request):
    """Document Verification & Public Registry Ledger Workstation."""
    user = request.user
    is_staff = user.has_role(*REGISTRY_STAFF)
    is_issuer = user.has_role(*ISSUERS)
    student_profile = getattr(user, "student_profile", None)
    is_student_only = user.has_role(R.STUDENT) and not is_staff and student_profile is not None

    if not (is_staff or is_student_only):
        raise PermissionDenied("Access restricted to Registrar, Academic Leadership, and enrolled students.")

    q = request.GET.get("q", "").strip()
    run_verify = request.GET.get("verify") == "1"
    category = request.GET.get("category", "all").strip()

    verification_result = None
    inspected_credential = None

    if q:
        verification_result = verify_credential(
            q,
            requester_name=user.full_name,
            requester_detail=user.primary_role_name,
            requester_category=VerificationEvent.RequesterCategory.INTERNAL,
            method=VerificationEvent.Method.STAFF_PORTAL,
            ip_address=_client_ip(request),
            actor=user,
            record_event=run_verify,
        )
        inspected_credential = verification_result["credential"] if verification_result else None
        if is_student_only and inspected_credential and inspected_credential.student_id != student_profile.pk:
            # Students can verify authenticity status but cannot view other students' private dossiers
            if not run_verify:
                inspected_credential = None
                verification_result = None
    else:
        # Default hero inspection: most recent verified credential (own for students, latest global for staff)
        base_qs = IssuedCredential.objects.select_related(
            "student", "student__user", "student__program", "student__program__department", "issued_by", "revoked_by", "superseded_by"
        )
        if is_student_only:
            base_qs = base_qs.filter(student=student_profile)
        inspected_credential = base_qs.filter(status=IssuedCredential.Status.VERIFIED).first() or base_qs.first()
        if inspected_credential:
            verification_result = {
                "query": inspected_credential.serial_number,
                "credential": inspected_credential,
                "status": inspected_credential.status,
                "is_authentic": inspected_credential.status == IssuedCredential.Status.VERIFIED,
                "tamper_detected": False,
                "event": None,
            }

    # Verification audit trail table
    events_qs = VerificationEvent.objects.select_related("credential", "credential__student", "credential__student__user", "credential__student__program")
    if is_student_only:
        events_qs = events_qs.filter(credential__student=student_profile)

    if category in dict(VerificationEvent.RequesterCategory.choices):
        events_qs = events_qs.filter(requester_category=category)

    events_page = Paginator(events_qs, 12).get_page(request.GET.get("page"))

    # Recent credentials directory for quick switching
    recent_creds_qs = IssuedCredential.objects.select_related("student", "student__user", "student__program")
    if is_student_only:
        recent_creds_qs = recent_creds_qs.filter(student=student_profile)
    recent_credentials = recent_creds_qs[:8]

    kpis = get_registry_kpis()
    if is_student_only:
        own_events = VerificationEvent.objects.filter(credential__student=student_profile)
        kpis["total_events"] = own_events.count()
        kpis["employer_events"] = own_events.filter(requester_category=VerificationEvent.RequesterCategory.EMPLOYER).count()
        kpis["graduate_events"] = own_events.filter(requester_category=VerificationEvent.RequesterCategory.GRADUATE_PORTAL).count()
        kpis["foreign_events"] = own_events.filter(requester_category=VerificationEvent.RequesterCategory.FOREIGN_EVALUATOR).count()

    return render(
        request,
        "verification/ledger.html",
        {
            "query": q,
            "result": verification_result,
            "cred": inspected_credential,
            "events_page": events_page,
            "recent_credentials": recent_credentials,
            "selected_category": category,
            "kpis": kpis,
            "is_staff": is_staff,
            "is_issuer": is_issuer,
            "is_student_only": is_student_only,
        },
    )


def public_verify_portal(request):
    """Unauthenticated Public Registry Portal for employers, graduate schools, and evaluators."""
    q = (request.POST.get("q") if request.method == "POST" else request.GET.get("q", "")).strip()
    requester_name = request.POST.get("requester_name", "").strip() if request.method == "POST" else ""
    requester_category = (
        request.POST.get("requester_category", VerificationEvent.RequesterCategory.PUBLIC)
        if request.method == "POST"
        else VerificationEvent.RequesterCategory.PUBLIC
    )

    form = PublicVerifyForm(
        request.POST if request.method == "POST" else ({"q": q} if q else None)
    )
    result = None

    if request.method == "POST" and form.is_valid():
        result = verify_credential(
            form.cleaned_data["q"],
            requester_name=form.cleaned_data.get("requester_name") or "Public Registry Visitor",
            requester_category=form.cleaned_data.get("requester_category") or VerificationEvent.RequesterCategory.PUBLIC,
            method=VerificationEvent.Method.PUBLIC_REGISTRY,
            ip_address=_client_ip(request),
            actor=request.user if request.user.is_authenticated else None,
            record_event=True,
        )
    elif request.method == "GET" and q:
        result = verify_credential(
            q,
            requester_name="Direct Permalink Verifier",
            requester_category=VerificationEvent.RequesterCategory.PUBLIC,
            method=VerificationEvent.Method.QR_SCAN if request.GET.get("src") == "qr" else VerificationEvent.Method.PUBLIC_REGISTRY,
            ip_address=_client_ip(request),
            actor=request.user if request.user.is_authenticated else None,
            record_event=True,
        )

    kpis = get_registry_kpis()
    return render(
        request,
        "verification/public_portal.html",
        {
            "form": form,
            "result": result,
            "cred": result["credential"] if result else None,
            "kpis": kpis,
        },
    )


@login_required
def issue_credential_view(request):
    """Issue and cryptographically seal a new academic credential."""
    if not request.user.has_role(*ISSUERS):
        raise PermissionDenied("Only the Office of the Registrar or University Administration may issue credentials.")

    if request.method == "POST":
        form = IssueCredentialForm(request.POST)
        if form.is_valid():
            cred = issue_credential(
                student=form.cleaned_data["student"],
                credential_type=form.cleaned_data["credential_type"],
                issued_by=request.user,
                recipient_name=form.cleaned_data.get("recipient_name", ""),
                title=form.cleaned_data.get("title", ""),
                supersede_existing=form.cleaned_data.get("supersede_existing", True),
            )
            messages.success(
                request,
                f"Credential {cred.serial_number} sealed and anchored at Block #{cred.block_number:,}.",
            )
            return redirect(f"/verification/?q={cred.serial_number}")
    else:
        initial = {}
        if request.GET.get("student"):
            initial["student"] = request.GET.get("student")
        form = IssueCredentialForm(initial=initial)

    return render(request, "verification/issue.html", {"form": form})


@login_required
@require_POST
def revoke_credential_view(request, pk):
    """Revoke an active credential with mandatory registrar reason."""
    if not request.user.has_role(*ISSUERS):
        raise PermissionDenied("Only the Office of the Registrar or University Administration may revoke credentials.")

    cred = get_object_or_404(IssuedCredential, pk=pk)
    reason = request.POST.get("reason", "").strip()
    try:
        revoke_credential(cred, request.user, reason)
        messages.success(request, f"Credential {cred.serial_number} has been permanently revoked.")
    except ValidationError as exc:
        messages.error(request, exc.message if hasattr(exc, "message") else str(exc))
    return redirect(f"/verification/?q={cred.serial_number}")


def credential_receipt_json(request, serial_number):
    """Download W3C Verifiable Credential v2.0 JSON-LD cryptographic receipt."""
    cred = get_object_or_404(IssuedCredential.objects.select_related("student", "student__user", "student__program"), serial_number=serial_number)
    receipt = build_w3c_receipt(cred)
    if request.GET.get("download") == "1":
        resp = HttpResponse(json.dumps(receipt, indent=2), content_type="application/ld+json")
        resp["Content-Disposition"] = f'attachment; filename="{cred.serial_number}-evidence-bag.jsonld"'
        return resp
    return JsonResponse(receipt, json_dumps_params={"indent": 2})


@login_required
def export_verification_csv(request):
    """Export FERPA 34 CFR §99.32 verification access journal to CSV."""
    if not request.user.has_role(*ISSUERS):
        raise PermissionDenied("Only Registrar or Administrative officers may export the verification ledger.")

    events = VerificationEvent.objects.select_related("credential", "credential__student", "credential__student__user").all()
    audit.log("export.verification_ledger", model_label="verification.VerificationEvent", actor=request.user, reason=f"rows={events.count()}")

    resp = HttpResponse(content_type="text/csv")
    resp["Content-Disposition"] = f'attachment; filename="verification_audit_ledger_{timezone.localdate()}.csv"'
    writer = csv.writer(resp)
    writer.writerow(
        ["Timestamp (UTC)", "Queried Identifier", "Subject", "Credential Type", "Requesting Entity", "Category", "Method", "Integrity Status", "IP Address"]
    )
    for ev in events:
        writer.writerow(
            [
                ev.created_at.strftime("%Y-%m-%d %H:%M:%S"),
                ev.queried_identifier,
                ev.subject_label,
                ev.credential.get_credential_type_display() if ev.credential else "Unmatched",
                ev.requester_name,
                ev.get_requester_category_display(),
                ev.get_method_display(),
                ev.get_result_status_display(),
                ev.ip_address,
            ]
        )
    return resp
