from decimal import Decimal
from django import forms
from apps.core.forms import StyledFormMixin
from .models import Assessment, GradeAmendment, GradingBand


class AssessmentForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Assessment
        fields = ["title", "assessment_type", "maximum_marks", "weight", "deadline"]
        widgets = {
            "deadline": forms.DateInput(attrs={"type": "date"}),
        }

    def clean_weight(self):
        w = self.cleaned_data.get("weight")
        if w is None or w <= Decimal("0.00") or w > Decimal("100.00"):
            raise forms.ValidationError("Assessment weight must be between 0.01% and 100.00%.")
        return w

    def clean_maximum_marks(self):
        m = self.cleaned_data.get("maximum_marks")
        if m is None or m <= Decimal("0.00"):
            raise forms.ValidationError("Maximum marks must be greater than zero.")
        return m


class GradeAmendmentForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = GradeAmendment
        fields = ["new_score", "reason"]
        widgets = {
            "reason": forms.Textarea(attrs={"rows": 3, "placeholder": "State the academic or clerical justification for this grade amendment..."}),
        }

    def clean_new_score(self):
        score = self.cleaned_data.get("new_score")
        if score is None or score < Decimal("0.00") or score > Decimal("100.00"):
            raise forms.ValidationError("New composite score must be between 0.00% and 100.00%.")
        return score


class GradingBandForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = GradingBand
        fields = ["letter", "min_score", "max_score", "grade_point", "passed", "display_order"]
