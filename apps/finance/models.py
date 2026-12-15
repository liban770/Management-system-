from decimal import Decimal
from django.conf import settings
from django.db import models
from django.utils import timezone


class FeeCategory(models.Model):
    """Categorization for fees (e.g. Tuition, Lab, Technology, Activity)."""
    name = models.CharField(max_length=100)
    code = models.CharField(max_length=20, unique=True)
    description = models.TextField(blank=True)
    is_per_credit = models.BooleanField(
        default=False,
        help_text="If true, fee is multiplied by the student's enrolled credit hours."
    )

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "Fee categories"

    def __str__(self):
        return f"{self.name} ({self.code})"


class FeeStructure(models.Model):
    """Fee rate scheduled by academic year and optional academic program."""
    name = models.CharField(max_length=150)
    category = models.ForeignKey(FeeCategory, on_delete=models.CASCADE, related_name="structures")
    academic_year = models.ForeignKey("institutions.AcademicYear", on_delete=models.CASCADE, related_name="fee_structures")
    program = models.ForeignKey(
        "institutions.AcademicProgram",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="fee_structures",
        help_text="Leave blank if fee applies to all programs institution-wide."
    )
    amount = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["academic_year", "program", "category"]

    def __str__(self):
        prog = self.program.code if self.program else "Institution-wide"
        return f"{self.name} - {prog}: ${self.amount}"


class Invoice(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        ISSUED = "issued", "Issued / Unpaid"
        PARTIALLY_PAID = "partially_paid", "Partially Paid"
        PAID = "paid", "Paid & Settled"
        OVERDUE = "overdue", "Overdue"
        VOID = "void", "Void"

    invoice_number = models.CharField(max_length=30, unique=True, db_index=True)
    student = models.ForeignKey("students.Student", on_delete=models.CASCADE, related_name="invoices")
    semester = models.ForeignKey("institutions.Semester", on_delete=models.CASCADE, related_name="invoices")
    title = models.CharField(max_length=150)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.ISSUED, db_index=True)
    issue_date = models.DateField(default=timezone.localdate)
    due_date = models.DateField()
    subtotal = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    discount_amount = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    total_amount = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    paid_amount = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    issued_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-issue_date", "-id"]

    def __str__(self):
        return f"{self.invoice_number} - {self.student.student_number} (${self.total_amount})"

    @property
    def balance_due(self):
        bal = self.total_amount - self.paid_amount
        return max(Decimal("0.00"), bal)

    @property
    def is_settled(self):
        return self.status == self.Status.PAID or self.balance_due == Decimal("0.00")

    def update_totals(self):
        items_total = sum((item.amount for item in self.items.all()), Decimal("0.00"))
        self.subtotal = items_total
        self.total_amount = max(Decimal("0.00"), self.subtotal - self.discount_amount)
        if self.paid_amount >= self.total_amount and self.total_amount > Decimal("0.00"):
            self.status = self.Status.PAID
        elif self.paid_amount > Decimal("0.00"):
            self.status = self.Status.PARTIALLY_PAID
        elif self.status not in [self.Status.DRAFT, self.Status.VOID]:
            if self.due_date < timezone.localdate():
                self.status = self.Status.OVERDUE
            else:
                self.status = self.Status.ISSUED
        self.save()


class InvoiceItem(models.Model):
    invoice = models.ForeignKey(Invoice, on_delete=models.CASCADE, related_name="items")
    category = models.ForeignKey(FeeCategory, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    description = models.CharField(max_length=200)
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)
    quantity = models.DecimalField(max_digits=6, decimal_places=2, default=Decimal("1.00"))
    amount = models.DecimalField(max_digits=10, decimal_places=2)

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return f"{self.description} (${self.amount})"

    def save(self, *args, **kwargs):
        self.amount = (self.unit_price * self.quantity).quantize(Decimal("0.01"))
        super().save(*args, **kwargs)


class Payment(models.Model):
    class Method(models.TextChoices):
        ACH = "ach", "Direct ACH / Bank Transfer"
        WIRE = "wire", "International Wire"
        CARD = "card", "Credit / Debit Card"
        CASH = "cash", "Cashier Counter (Cash)"
        CHEQUE = "cheque", "Bank Cheque"
        SCHOLARSHIP = "scholarship", "Institutional Scholarship / Sponsorship"

    class Status(models.TextChoices):
        CLEARED = "cleared", "Cleared"
        PENDING = "pending", "Pending Clearance"
        FAILED = "failed", "Failed"
        REFUNDED = "refunded", "Refunded"

    receipt_number = models.CharField(max_length=30, unique=True, db_index=True)
    student = models.ForeignKey("students.Student", on_delete=models.CASCADE, related_name="payments")
    invoice = models.ForeignKey(Invoice, null=True, blank=True, on_delete=models.SET_NULL, related_name="payments")
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    payment_method = models.CharField(max_length=20, choices=Method.choices, default=Method.CARD)
    transaction_reference = models.CharField(max_length=100, blank=True)
    status = models.CharField(max_length=15, choices=Status.choices, default=Status.CLEARED, db_index=True)
    received_at = models.DateTimeField(default=timezone.now)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["-received_at", "-id"]

    def __str__(self):
        return f"{self.receipt_number} - {self.student.student_number}: ${self.amount} ({self.get_status_display()})"


class FinancialHold(models.Model):
    student = models.ForeignKey("students.Student", on_delete=models.CASCADE, related_name="financial_holds")
    reason = models.TextField()
    amount_owed = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    placed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    placed_at = models.DateTimeField(auto_now_add=True)
    resolved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    resolved_at = models.DateTimeField(null=True, blank=True)
    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        ordering = ["-placed_at"]

    def __str__(self):
        state = "Active" if self.is_active else "Resolved"
        return f"Hold for {self.student.student_number} ({state}): {self.reason[:40]}"
