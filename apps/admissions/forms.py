from django import forms

from apps.core.forms import StyledForm, StyledModelForm
from apps.institutions.models import Semester

from .models import Applicant


class ApplicantForm(StyledModelForm):
    class Meta:
        model = Applicant
        fields = ["full_name", "date_of_birth", "gender", "email", "phone", "address", "previous_education",
                  "desired_program", "intake"]

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.fields["intake"].queryset = Semester.objects.exclude(status__in=["completed", "archived"])
        from apps.institutions.models import AcademicProgram
        self.fields["desired_program"].queryset = AcademicProgram.objects.filter(status="active")


class ReviewForm(StyledModelForm):
    class Meta:
        model = Applicant
        fields = ["assigned_reviewer", "documents_verified", "reviewer_notes"]


class TransitionForm(StyledForm):
    to = forms.ChoiceField(label="New status", choices=[])
    reason = forms.CharField(widget=forms.Textarea, required=False, help_text="Required for decisions and information requests.")

    def __init__(self, applicant, *a, **kw):
        super().__init__(*a, **kw)
        self.fields["to"].choices = applicant.allowed_next


class StatusLookupForm(StyledForm):
    application_number = forms.CharField()
    email = forms.EmailField()
