from decimal import Decimal
from django import forms
from apps.core.forms import StyledFormMixin
from apps.institutions.models import Semester
from apps.students.models import Student

from .models import FeeCategory, FeeStructure, FinancialHold, Invoice, InvoiceItem, Payment


class PaymentForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Payment
        fields = ["amount", "payment_method", "transaction_reference", "invoice", "notes"]
        widgets = {
            "notes": forms.Textarea(attrs={"rows": 2, "placeholder": "Deposit reference, cashier notes, or transaction memo..."}),
        }

    def __init__(self, *args, student=None, **kwargs):
        super().__init__(*args, **kwargs)
        if student:
            self.fields["invoice"].queryset = student.invoices.exclude(
                status__in=[Invoice.Status.PAID, Invoice.Status.VOID]
            ).order_by("due_date")
            self.fields["invoice"].required = False
            self.fields["invoice"].empty_label = "Apply across oldest unpaid charges"
        else:
            self.fields["invoice"].queryset = Invoice.objects.none()

    def clean_amount(self):
        amt = self.cleaned_data.get("amount")
        if amt is None or amt <= Decimal("0.00"):
            raise forms.ValidationError("Payment amount must be greater than zero.")
        return amt


class InvoiceForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Invoice
        fields = ["student", "semester", "title", "due_date", "discount_amount", "notes"]
        widgets = {
            "due_date": forms.DateInput(attrs={"type": "date"}),
            "notes": forms.Textarea(attrs={"rows": 2, "placeholder": "Bursar memo, special billing terms, or payment plan schedule..."}),
        }

    def clean_discount_amount(self):
        disc = self.cleaned_data.get("discount_amount") or Decimal("0.00")
        if disc < Decimal("0.00"):
            raise forms.ValidationError("Discount cannot be negative.")
        return disc


class FinancialHoldForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = FinancialHold
        fields = ["reason", "amount_owed"]
        widgets = {
            "reason": forms.Textarea(attrs={"rows": 3, "placeholder": "State the financial basis for placing this hold (e.g. Unsettled tuition balance past deadline)..."}),
        }

    def clean_amount_owed(self):
        amt = self.cleaned_data.get("amount_owed") or Decimal("0.00")
        if amt < Decimal("0.00"):
            raise forms.ValidationError("Amount owed cannot be negative.")
        return amt


class BatchBillForm(StyledFormMixin, forms.Form):
    semester = forms.ModelChoiceField(
        queryset=Semester.objects.all().order_by("-start_date"),
        empty_label="Select Academic Semester for Batch Billing"
    )
    confirm = forms.BooleanField(
        required=True,
        label="I confirm batch generation of tuition invoices for all eligible enrolled students in this semester."
    )


class FeeStructureForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = FeeStructure
        fields = ["name", "category", "academic_year", "program", "amount", "is_active"]
