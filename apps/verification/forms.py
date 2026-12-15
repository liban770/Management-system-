from django import forms
from apps.students.models import Student
from .models import IssuedCredential, VerificationEvent


class IssueCredentialForm(forms.Form):
    student = forms.ModelChoiceField(
        queryset=Student.objects.select_related("user", "program").order_by("student_number"),
        widget=forms.Select(attrs={"class": "input"}),
        label="Student Subject",
    )
    credential_type = forms.ChoiceField(
        choices=IssuedCredential.CredentialType.choices,
        widget=forms.Select(attrs={"class": "input"}),
        label="Credential Classification",
    )
    recipient_name = forms.CharField(
        required=False,
        max_length=200,
        widget=forms.TextInput(
            attrs={"class": "input", "placeholder": "e.g. Stanford Univ. Grad Admissions or World Education Services"}
        ),
        label="Authorized Recipient (Optional)",
    )
    title = forms.CharField(
        required=False,
        max_length=200,
        widget=forms.TextInput(
            attrs={"class": "input", "placeholder": "Leave blank to auto-generate from program & credential type"}
        ),
        label="Custom Credential Title (Optional)",
    )
    supersede_existing = forms.BooleanField(
        required=False,
        initial=True,
        widget=forms.CheckboxInput(attrs={"class": "checkbox"}),
        label="Mark any prior active credential of this type as Superseded",
    )


class PublicVerifyForm(forms.Form):
    q = forms.CharField(
        max_length=160,
        widget=forms.TextInput(
            attrs={
                "class": "input",
                "placeholder": "Enter Document Serial (e.g. TR-2026-0001), SHA-256 Digest, or Student UID...",
            }
        ),
        label="Document Serial, SHA-256 Hash, or Student UID",
    )
    requester_name = forms.CharField(
        required=False,
        max_length=160,
        widget=forms.TextInput(attrs={"class": "input", "placeholder": "Organization or Verifier Name (Optional)"}),
        label="Requesting Organization",
    )
    requester_category = forms.ChoiceField(
        required=False,
        choices=[
            (VerificationEvent.RequesterCategory.EMPLOYER, "Employer / Background Check"),
            (VerificationEvent.RequesterCategory.GRADUATE_PORTAL, "Graduate Admissions Portal"),
            (VerificationEvent.RequesterCategory.FOREIGN_EVALUATOR, "Foreign Credential Evaluator (WES/ECE)"),
            (VerificationEvent.RequesterCategory.PUBLIC, "General Public Verification"),
        ],
        initial=VerificationEvent.RequesterCategory.PUBLIC,
        widget=forms.Select(attrs={"class": "input"}),
        label="Verifier Category",
    )
