import csv
from decimal import Decimal
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Q
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from apps.accounts import roles as R
from apps.audit import services as audit
from apps.institutions.models import Semester
from apps.students.models import Student

from .forms import BatchBillForm, FinancialHoldForm, InvoiceForm, PaymentForm
from .models import FeeCategory, FeeStructure, FinancialHold, Invoice, InvoiceItem, Payment
from .services import (
    batch_generate_invoices,
    calculate_student_balance,
    generate_student_invoice,
    get_ledger_kpis,
    record_payment,
    toggle_financial_hold,
)

FINANCE_STAFF = (R.FINANCE, R.UNI_ADMIN, R.SUPER_ADMIN)


def require_finance_staff(user):
    if not user.has_role(*FINANCE_STAFF):
        raise PermissionDenied("Access restricted to Finance and Administration officers.")


@login_required
def ledger_view(request):
    """Institutional Finance & Invoicing Ledger matching design mockup."""
    user = request.user
    if user.has_role(R.STUDENT) and not user.has_role(*R.STAFF_ROLES):
        return redirect("finance:my_statement")

    require_finance_staff(user)

    # Filter by semester
    semester_id = request.GET.get("semester")
    semesters = Semester.objects.all().order_by("-start_date")
    curr_sem = Semester.objects.filter(status="active").first()

    selected_sem = None
    if semester_id:
        selected_sem = Semester.objects.filter(pk=semester_id).first()
    elif curr_sem:
        selected_sem = curr_sem

    invoices = Invoice.objects.select_related("student", "student__user", "student__program", "semester").all()
    if selected_sem:
        invoices = invoices.filter(semester=selected_sem)

    # Filter by status
    status_filter = request.GET.get("status")
    if status_filter:
        invoices = invoices.filter(status=status_filter)

    # Search query
    q = request.GET.get("q", "").strip()
    if q:
        invoices = invoices.filter(
            Q(invoice_number__icontains=q) |
            Q(student__student_number__icontains=q) |
            Q(student__user__first_name__icontains=q) |
            Q(student__user__last_name__icontains=q)
        )

    kpis = get_ledger_kpis(selected_sem)

    return render(request, "finance/ledger.html", {
        "invoices": invoices[:100],  # view top 100
        "total_count": invoices.count(),
        "semesters": semesters,
        "selected_semester": selected_sem,
        "status_filter": status_filter,
        "query": q,
        "kpis": kpis,
        "status_choices": Invoice.Status.choices,
    })


@login_required
def export_ledger_csv(request):
    """Exports financial invoice ledger to CSV format."""
    require_finance_staff(request.user)

    invoices = Invoice.objects.select_related("student", "student__user", "student__program", "semester").all()
    semester_id = request.GET.get("semester")
    if semester_id:
        invoices = invoices.filter(semester_id=semester_id)

    response = HttpResponse(content_type="text/csv")
    response["Content-Disposition"] = f'attachment; filename="invoicing_ledger_{timezone.localdate()}.csv"'

    writer = csv.writer(response)
    writer.writerow(["Invoice Number", "Student ID", "Student Name", "Program", "Semester", "Total Amount", "Paid Amount", "Balance Due", "Status", "Issue Date", "Due Date"])

    for inv in invoices:
        writer.writerow([
            inv.invoice_number,
            inv.student.student_number,
            inv.student.full_name,
            inv.student.program.code if inv.student.program else "",
            inv.semester.name,
            str(inv.total_amount),
            str(inv.paid_amount),
            str(inv.balance_due),
            inv.get_status_display(),
            inv.issue_date,
            inv.due_date,
        ])

    audit.log("export.finance_ledger", request.user, actor=request.user)
    return response


@login_required
def invoice_detail(request, pk):
    """Itemized Official Student Invoice view."""
    invoice = get_object_or_404(
        Invoice.objects.select_related("student", "student__user", "student__program", "semester", "issued_by"),
        pk=pk
    )
    user = request.user

    # Permission check: Student can view own; staff can view all
    if not user.has_role(*FINANCE_STAFF) and getattr(user.student_profile, "pk", None) != invoice.student_id:
        raise PermissionDenied("You do not have clearance to inspect this invoice.")

    payment_form = None
    if user.has_role(*FINANCE_STAFF):
        payment_form = PaymentForm(initial={"amount": invoice.balance_due, "invoice": invoice}, student=invoice.student)

    return render(request, "finance/invoice_detail.html", {
        "invoice": invoice,
        "payment_form": payment_form,
        "can_record": user.has_role(*FINANCE_STAFF),
    })


@login_required
def invoice_create(request):
    """Bursar manual direct invoice creation."""
    require_finance_staff(request.user)

    if request.method == "POST":
        form = InvoiceForm(request.POST)
        desc1 = request.POST.get("item_desc_1", "Direct Tuition & Assessment Fee")
        amt1 = request.POST.get("item_amt_1", "0.00")
        desc2 = request.POST.get("item_desc_2", "")
        amt2 = request.POST.get("item_amt_2", "0.00")

        if form.is_valid():
            try:
                amt1_val = Decimal(amt1) if amt1 else Decimal("0.00")
                amt2_val = Decimal(amt2) if amt2 else Decimal("0.00")
                custom_items = [(desc1, amt1_val, Decimal("1.00"), None)]
                if desc2 and amt2_val > Decimal("0.00"):
                    custom_items.append((desc2, amt2_val, Decimal("1.00"), None))

                inv = generate_student_invoice(
                    student=form.cleaned_data["student"],
                    semester=form.cleaned_data["semester"],
                    user=request.user,
                    custom_items=custom_items,
                    discount=form.cleaned_data["discount_amount"],
                    due_date=form.cleaned_data["due_date"]
                )
                messages.success(request, f"Invoice {inv.invoice_number} successfully issued.")
                return redirect("finance:invoice_detail", pk=inv.pk)
            except Exception as e:
                messages.error(request, f"Error issuing invoice: {e}")
    else:
        curr_sem = Semester.objects.filter(status="active").first()
        initial = {"semester": curr_sem}
        student_id = request.GET.get("student")
        if student_id:
            initial["student"] = student_id
        form = InvoiceForm(initial=initial)

    return render(request, "finance/invoice_create.html", {"form": form})


@login_required
def batch_bill_view(request):
    """Institutional Batch Invoicing tool."""
    require_finance_staff(request.user)

    if request.method == "POST":
        form = BatchBillForm(request.POST)
        if form.is_valid():
            sem = form.cleaned_data["semester"]
            result = batch_generate_invoices(sem, user=request.user)
            messages.success(
                request,
                f"Batch billing completed for {sem.name}: {result['count']} invoices generated totaling ${result['total_billed']:,.2f}."
            )
            return redirect("finance:ledger")
    else:
        form = BatchBillForm()

    return render(request, "finance/batch_bill.html", {"form": form})


@login_required
def student_statement_view(request, student_id):
    """
    Student Billing & Fee Statement Workstation matching design mockup.
    Includes dossier, cumulative metrics, outstanding balance hero card,
    transaction history, payment recording, and financial hold controls.
    """
    user = request.user
    student = get_object_or_404(
        Student.objects.select_related("user", "program", "program__department", "intake"),
        pk=student_id
    )

    if not user.has_role(*FINANCE_STAFF) and getattr(user.student_profile, "pk", None) != student.pk:
        raise PermissionDenied("You do not have clearance to view this student statement.")

    statement = calculate_student_balance(student)
    can_manage = user.has_role(*FINANCE_STAFF)

    payment_form = PaymentForm(student=student) if can_manage else None
    hold_form = FinancialHoldForm(initial={"amount_owed": statement["current_balance"]}) if can_manage else None

    return render(request, "finance/statement.html", {
        "student": student,
        "statement": statement,
        "can_manage": can_manage,
        "payment_form": payment_form,
        "hold_form": hold_form,
    })


@login_required
def my_statement(request):
    """Student portal self-service view of own billing statement."""
    user = request.user
    if not user.has_role(R.STUDENT):
        first_student = Student.objects.first()
        if first_student:
            return student_statement_view(request, student_id=first_student.pk)
        raise Http404("No student accounts registered.")

    student = getattr(user, "student_profile", None)
    if not student:
        raise Http404("Student profile not found.")

    return student_statement_view(request, student_id=student.pk)


@login_required
def record_payment_view(request, student_id):
    """POST handler to record a payment or apply credit for a student."""
    require_finance_staff(request.user)
    student = get_object_or_404(Student, pk=student_id)

    if request.method == "POST":
        form = PaymentForm(request.POST, student=student)
        if form.is_valid():
            try:
                p = record_payment(
                    student=student,
                    amount=form.cleaned_data["amount"],
                    method=form.cleaned_data["payment_method"],
                    ref=form.cleaned_data["transaction_reference"],
                    invoice=form.cleaned_data["invoice"],
                    user=request.user,
                    notes=form.cleaned_data["notes"],
                )
                messages.success(request, f"Payment receipt {p.receipt_number} of ${p.amount:,.2f} recorded.")
            except ValidationError as e:
                messages.error(request, str(e))
        else:
            messages.error(request, "Invalid payment submission. Please verify the amount.")

    return redirect("finance:student_statement", student_id=student_id)


@login_required
def toggle_hold_view(request, student_id):
    """POST handler to place or clear Bursar financial holds."""
    require_finance_staff(request.user)
    student = get_object_or_404(Student, pk=student_id)

    if request.method == "POST":
        action = request.POST.get("action")
        if action == "place":
            form = FinancialHoldForm(request.POST)
            if form.is_valid():
                toggle_financial_hold(
                    student=student,
                    active=True,
                    reason=form.cleaned_data["reason"],
                    amount_owed=form.cleaned_data["amount_owed"],
                    user=request.user
                )
                messages.warning(request, f"Financial hold placed on student {student.student_number}.")
            else:
                messages.error(request, "Failed to place hold. Please provide a reason.")
        elif action == "resolve":
            toggle_financial_hold(student=student, active=False, reason="Bursar manual clearance", user=request.user)
            messages.success(request, f"Financial hold cleared for student {student.student_number}.")

    return redirect("finance:student_statement", student_id=student_id)
