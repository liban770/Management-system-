from django import forms
from django.conf import settings
from django.core.exceptions import ValidationError

from apps.core.forms import StyledForm, StyledModelForm

from .models import Student, StudentDocument


class StudentEditForm(StyledModelForm):
    class Meta:
        model = Student
        fields = ["date_of_birth", "phone", "address", "emergency_contact", "current_academic_level", "financial_hold"]


class StudentSelfEditForm(StyledModelForm):
    """Students may only edit their own contact details, never verified academic data."""
    class Meta:
        model = Student
        fields = ["phone", "address", "emergency_contact"]


class StatusChangeForm(StyledForm):
    new_status = forms.ChoiceField(choices=[])
    reason = forms.CharField(widget=forms.Textarea, required=False)

    def __init__(self, student, *a, **kw):
        super().__init__(*a, **kw)
        self.fields["new_status"].choices = [(s, Student.Status(s).label) for s in Student.TRANSITIONS[student.enrollment_status]]


class DocumentForm(StyledModelForm):
    class Meta:
        model = StudentDocument
        fields = ["document_type", "file"]

    def clean_file(self):
        f = self.cleaned_data["file"]
        ext = "." + f.name.rsplit(".", 1)[-1].lower() if "." in f.name else ""
        if ext not in settings.UPLOAD_ALLOWED_EXTENSIONS:
            raise ValidationError(f"Allowed file types: {', '.join(settings.UPLOAD_ALLOWED_EXTENSIONS)}")
        if f.size > settings.UPLOAD_MAX_BYTES:
            raise ValidationError("File is too large (max 5 MB).")
        return f
