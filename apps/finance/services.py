from decimal import Decimal
from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.db.models import Q, Sum
from django.utils import timezone

from apps.audit import services as audit
from apps.notifications.services import notify
from apps.registration.models import CourseRegistration
from apps.students.models import Student

from .models import FeeCategory, FeeStructure, FinancialHold, Invoice, InvoiceItem, Payment

DEFAULT_CATEGORIES = [
    ("Tuition Fee", "TUITION", "Academic tuition fee per enrolled credit hour", True),
    ("Laboratory & Practical Fee", "LAB", "Science, computing, and engineering laboratory access", False),
    ("Technology & Computing Fee", "TECH", "Campus network, LMS platform, and student workstation licenses", False),
    ("Student Activity & Athletic Fee", "ACTIVITY", "Campus student union, athletics, and student welfare fund", False),
    ("Health & Medical Services", "HEALTH", "Campus health clinic access and emergency medical coverage", False),
    ("Registration & Processing Fee", "REG", "Administrative course enrollment and examination scheduling", False),
]


def ensure_default_fee_categories():
    for name, code, desc, per_cr in DEFAULT_CATEGORIES:
        FeeCategory.objects.get_or_create(
            code=code,
            defaults={"name": name, "description": desc, "is_per_credit": per_cr}
        )


def calculate_student_balance(student):
    """
    Computes a student's full financial statement:
    cumulative billed, total settled, current balance, overdue amount,
    itemized invoices, cleared payments, and active bursar holds.
    """
    invoices = student.invoices.exclude(status=Invoice.Status.VOID).order_by("-issue_date", "-id")
    payments = student.payments.filter(status=Payment.Status.CLEARED).order_by("-received_at", "-id")
    active_holds = student.financial_holds.filter(is_active=True)

    cumulative_billed = sum((inv.total_amount for inv in invoices), Decimal("0.00"))
    total_settled = sum((p.amount for p in payments), Decimal("0.00"))
    current_balance = sum((inv.balance_due for inv in invoices), Decimal("0.00"))

    today = timezone.localdate()
    overdue_amount = sum(
        (inv.balance_due for inv in invoices if inv.due_date < today and inv.balance_due > Decimal("0.00")),
        Decimal("0.00")
    )

    return {
        "student": student,
        "cumulative_billed": cumulative_billed,
        "total_settled": total_settled,
        "current_balance": current_balance,
        "overdue_amount": overdue_amount,
        "invoices": list(invoices),
        "payments": list(payments),
        "active_holds": list(active_holds),
        "has_financial_hold": student.financial_hold or len(active_holds) > 0,
    }


@transaction.atomic
def record_payment(student, amount, method, ref="", invoice=None, user=None, notes=""):
    """
    Records a cleared payment receipt and applies it against student accounts receivable.
    Automatically closes or partially settles unpaid invoices and lifts holds if balance is cleared.
    """
    if amount <= Decimal("0.00"):
        raise ValidationError("Payment amount must be greater than zero.")

    # Unique receipt number
    year = timezone.now().year
    seq = Payment.objects.filter(received_at__year=year).count() + 1
    receipt_no = f"REC-{year}-{student.id:04d}-{seq:04d}"

    payment = Payment.objects.create(
        receipt_number=receipt_no,
        student=student,
        invoice=invoice,
        amount=amount,
        payment_method=method,
        transaction_reference=ref,
        status=Payment.Status.CLEARED,
        received_at=timezone.now(),
        recorded_by=user,
        notes=notes,
    )

    # Apply payment to invoices
    remaining = amount
    if invoice and invoice.balance_due > Decimal("0.00"):
        alloc = min(remaining, invoice.balance_due)
        invoice.paid_amount += alloc
        remaining -= alloc
        invoice.update_totals()

    # If surplus or general payment, apply sequentially to oldest unsettled invoices
    if remaining > Decimal("0.00"):
        unpaid_invoices = student.invoices.filter(
            status__in=[Invoice.Status.ISSUED, Invoice.Status.PARTIALLY_PAID, Invoice.Status.OVERDUE]
        ).order_by("due_date", "id")

        for inv in unpaid_invoices:
            if remaining <= Decimal("0.00"):
                break
            alloc = min(remaining, inv.balance_due)
            inv.paid_amount += alloc
            remaining -= alloc
            inv.update_totals()

    # Check if student's overdue/total balance is now cleared to auto-resolve financial hold
    bal = calculate_student_balance(student)
    if bal["current_balance"] == Decimal("0.00") and student.financial_hold:
        toggle_financial_hold(student, active=False, reason="Auto-resolved: Full account settlement cleared.", user=user)

    audit.log(
        "finance.payment_recorded",
        payment,
        actor=user,
        new={"receipt": receipt_no, "amount": str(amount), "student": student.student_number}
    )

    notify(
        student.user,
        f"Payment receipt issued: {receipt_no}",
        body=f"Your payment of ${amount:,.2f} ({payment.get_payment_method_display()}) has cleared.",
        url="/finance/my-statement/",
        dedupe_key=f"pay-{payment.pk}"
    )

    return payment


@transaction.atomic
def generate_student_invoice(student, semester, user=None, custom_items=None, discount=Decimal("0.00"), due_date=None):
    """
    Creates an itemized tuition and fees invoice for a student in a semester.
    """
    ensure_default_fee_categories()
    year = semester.academic_year
    year_str = str(year.name)[:4] if year else str(timezone.now().year)
    seq = Invoice.objects.filter(semester=semester).count() + 1
    inv_no = f"INV-{year_str}-{student.id:04d}-{seq:04d}"

    if not due_date:
        due_date = semester.start_date if semester.start_date > timezone.localdate() else (timezone.localdate() + timezone.timedelta(days=30))

    title = f"{semester.academic_year.name} — {semester.name} Tuition & Institutional Fees"

    invoice = Invoice.objects.create(
        invoice_number=inv_no,
        student=student,
        semester=semester,
        title=title,
        status=Invoice.Status.ISSUED,
        issue_date=timezone.localdate(),
        due_date=due_date,
        discount_amount=discount,
        issued_by=user,
    )

    if custom_items:
        for desc, price, qty, cat in custom_items:
            InvoiceItem.objects.create(
                invoice=invoice,
                category=cat,
                description=desc,
                unit_price=price,
                quantity=qty,
            )
    else:
        # Auto-compute based on course registrations in this semester
        regs = CourseRegistration.objects.filter(
            student=student,
            offering__semester=semester,
            status__in=CourseRegistration.ACTIVE_STATES
        ).select_related("offering__course")

        enrolled_credits = sum((r.offering.course.credit_hours for r in regs), 0)
        if enrolled_credits == 0:
            enrolled_credits = 15  # standard term load baseline if not registered yet

        # Fee structures for this year & program
        structures = FeeStructure.objects.filter(
            academic_year=year,
            is_active=True
        ).filter(models.Q(program=student.program) | models.Q(program__isnull=True))

        tuition_cat = FeeCategory.objects.filter(code="TUITION").first()
        per_credit_rate = Decimal("150.00")  # default baseline per-credit rate
        if tuition_cat:
            tuition_struct = structures.filter(category=tuition_cat).first()
            if tuition_struct:
                per_credit_rate = tuition_struct.amount

        # 1. Tuition Line Item
        InvoiceItem.objects.create(
            invoice=invoice,
            category=tuition_cat,
            description=f"Instructional Tuition ({enrolled_credits} Credit Hours @ ${per_credit_rate}/CR)",
            unit_price=per_credit_rate,
            quantity=Decimal(str(enrolled_credits)),
        )

        # 2. Institutional Standard Fees
        other_cats = [
            ("TECH", "Technology & Campus Digital Systems Fee", Decimal("120.00")),
            ("ACTIVITY", "Student Activity & Campus Welfare Fund", Decimal("50.00")),
            ("HEALTH", "Campus Health & Medical Services Fee", Decimal("75.00")),
            ("REG", "Semester Registration & Records Processing", Decimal("45.00")),
        ]
        for c_code, desc, def_amt in other_cats:
            cat = FeeCategory.objects.filter(code=c_code).first()
            amt = def_amt
            if cat:
                st = structures.filter(category=cat).first()
                if st:
                    amt = st.amount
            InvoiceItem.objects.create(
                invoice=invoice,
                category=cat,
                description=desc,
                unit_price=amt,
                quantity=Decimal("1.00"),
            )

    invoice.update_totals()

    audit.log(
        "finance.invoice_generated",
        invoice,
        actor=user,
        new={"invoice": inv_no, "total": str(invoice.total_amount), "student": student.student_number}
    )

    notify(
        student.user,
        f"Tuition Invoice Issued: {inv_no}",
        body=f"Your statement for {semester.name} is ${invoice.total_amount:,.2f}. Due date: {due_date}.",
        url="/finance/my-statement/",
        dedupe_key=f"inv-{invoice.pk}"
    )

    return invoice


@transaction.atomic
def batch_generate_invoices(semester, user=None):
    """
    Generates invoices for all enrolled students with active course registrations in semester.
    """
    active_students = Student.objects.filter(
        registrations__offering__semester=semester,
        registrations__status__in=CourseRegistration.ACTIVE_STATES
    ).distinct()

    count = 0
    total_billed = Decimal("0.00")
    for s in active_students:
        # Check if invoice already issued
        if not Invoice.objects.filter(student=s, semester=semester).exclude(status=Invoice.Status.VOID).exists():
            inv = generate_student_invoice(s, semester, user=user)
            count += 1
            total_billed += inv.total_amount

    return {"count": count, "total_billed": total_billed}


@transaction.atomic
def toggle_financial_hold(student, active, reason="", amount_owed=None, user=None):
    """
    Places or resolves a formal Bursar financial hold on a student account.
    """
    student.financial_hold = active
    student.save(update_fields=["financial_hold"])

    if active:
        hold = FinancialHold.objects.create(
            student=student,
            reason=reason or "Outstanding account balance past due date.",
            amount_owed=amount_owed or Decimal("0.00"),
            placed_by=user,
            is_active=True,
        )
        audit.log(
            "finance.hold_placed",
            student,
            actor=user,
            new={"student": student.student_number, "reason": reason}
        )
        notify(
            student.user,
            "Bursar Financial Hold Placed",
            body=f"A financial hold has been placed on your account. Reason: {reason}",
            url="/finance/my-statement/",
            dedupe_key=f"hold-{student.pk}"
        )
        return hold
    else:
        # Resolve active holds
        holds = student.financial_holds.filter(is_active=True)
        now = timezone.now()
        for h in holds:
            h.is_active = False
            h.resolved_at = now
            h.resolved_by = user
            h.save(update_fields=["is_active", "resolved_at", "resolved_by"])

        audit.log(
            "finance.hold_resolved",
            student,
            actor=user,
            new={"student": student.student_number, "reason": reason}
        )
        notify(
            student.user,
            "Bursar Financial Hold Cleared",
            body="Your financial hold has been resolved. Registration and credential issuance are restored.",
            url="/finance/my-statement/",
            dedupe_key=f"unhold-{student.pk}"
        )
        return None


def get_ledger_kpis(semester=None):
    """
    Computes top-level institutional financial metrics matching the design mockup:
    - Total Invoiced
    - Payments Received (Realized %)
    - Outstanding AR Balances
    - Overdue & Holds
    - Pending Reconciliation
    """
    invoices = Invoice.objects.exclude(status=Invoice.Status.VOID)
    payments = Payment.objects.filter(status=Payment.Status.CLEARED)

    if semester:
        invoices = invoices.filter(semester=semester)
        payments = payments.filter(invoice__semester=semester)

    total_invoiced = invoices.aggregate(s=Sum("total_amount"))["s"] or Decimal("0.00")
    payments_received = payments.aggregate(s=Sum("amount"))["s"] or Decimal("0.00")

    realized_pct = (
        round((payments_received / total_invoiced * Decimal("100.00")), 1)
        if total_invoiced > Decimal("0.00") else Decimal("0.00")
    )

    outstanding_ar = max(Decimal("0.00"), total_invoiced - payments_received)

    today = timezone.localdate()
    overdue_invoices = invoices.filter(
        due_date__lt=today,
        status__in=[Invoice.Status.ISSUED, Invoice.Status.PARTIALLY_PAID, Invoice.Status.OVERDUE]
    )
    overdue_amount = sum((inv.balance_due for inv in overdue_invoices), Decimal("0.00"))

    accounts_on_hold = Student.objects.filter(financial_hold=True).count()
    enrolled_accounts = invoices.values("student").distinct().count()

    return {
        "total_invoiced": total_invoiced,
        "payments_received": payments_received,
        "realized_pct": realized_pct,
        "outstanding_ar": outstanding_ar,
        "overdue_amount": overdue_amount,
        "accounts_on_hold": accounts_on_hold,
        "enrolled_accounts": enrolled_accounts,
    }
