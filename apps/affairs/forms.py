from decimal import Decimal
from django import forms
from apps.core.forms import StyledFormMixin
from apps.students.models import Student

from .models import AffairsCase, CaseNote


class CaseCreateForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = AffairsCase
        fields = ["student", "category", "priority", "subject", "description", "requested_relief"]
        widgets = {
            "description": forms.Textarea(attrs={"rows": 4, "placeholder": "Describe the incident, hardship context, or academic grievance in detail..."}),
            "requested_relief": forms.TextInput(attrs={"placeholder": "e.g. Micro-grant of $450, exam date reschedule, counseling referral..."}),
        }

    def __init__(self, *args, is_student=False, **kwargs):
        super().__init__(*args, **kwargs)
        if is_student:
            self.fields.pop("student", None)
            self.fields.pop("priority", None)


class CaseUpdateForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = AffairsCase
        fields = ["status", "priority", "assigned_to", "grant_amount_approved", "hearing_date", "hearing_location", "resolution_summary"]
        widgets = {
            "hearing_date": forms.DateTimeInput(attrs={"type": "datetime-local"}),
            "resolution_summary": forms.Textarea(attrs={"rows": 3, "placeholder": "Formal determination, action plan, or hearing findings..."}),
        }

    def clean_grant_amount_approved(self):
        amt = self.cleaned_data.get("grant_amount_approved")
        if amt is not None and amt < Decimal("0.00"):
            raise forms.ValidationError("Grant amount cannot be negative.")
        return amt


class CaseNoteForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = CaseNote
        fields = ["note_type", "content"]
        widgets = {
            "content": forms.Textarea(attrs={"rows": 3, "placeholder": "Add an internal note or formal message to the student..."}),
        }
