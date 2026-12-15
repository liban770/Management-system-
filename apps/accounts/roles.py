"""Role codes and the human-readable role catalogue (single source of truth)."""

SUPER_ADMIN = "SUPER_ADMIN"
UNI_ADMIN = "UNI_ADMIN"
REGISTRAR = "REGISTRAR"
DEAN = "DEAN"
HOD = "HOD"
LECTURER = "LECTURER"
STUDENT_AFFAIRS = "STUDENT_AFFAIRS"
FINANCE = "FINANCE"
ADMISSIONS = "ADMISSIONS"
LIBRARIAN = "LIBRARIAN"
STUDENT = "STUDENT"
PARENT = "PARENT"

ROLE_CATALOGUE = [
    (SUPER_ADMIN, "Super Administrator", "Technical operation: settings, security, accounts, audit. No grade or financial record authority."),
    (UNI_ADMIN, "University Administrator", "Institution structure, academic calendar, staff accounts, workflows."),
    (REGISTRAR, "Registrar", "Official student records, enrollment, registration approval."),
    (DEAN, "Dean", "Faculty-level dashboards and academic oversight within scope."),
    (HOD, "Head of Department", "Department courses, registrations, attendance and approvals."),
    (LECTURER, "Lecturer", "Assigned courses, attendance and (later) marks."),
    (STUDENT_AFFAIRS, "Student Affairs Officer", "Student services, excuses and activities."),
    (FINANCE, "Finance Officer", "Invoices and payments (no academic authority)."),
    (ADMISSIONS, "Admissions Officer", "Applications, documents and admission decisions."),
    (LIBRARIAN, "Librarian", "Library resources (optional module)."),
    (STUDENT, "Student", "Own profile, registration, timetable and attendance."),
    (PARENT, "Parent or Sponsor", "Authorized, student-consented read access."),
]

# Roles that may see every student record (institution-wide registry access).
GLOBAL_STUDENT_VIEW = (UNI_ADMIN, REGISTRAR, STUDENT_AFFAIRS)
STAFF_ROLES = (UNI_ADMIN, REGISTRAR, DEAN, HOD, LECTURER, STUDENT_AFFAIRS, ADMISSIONS, FINANCE, LIBRARIAN, SUPER_ADMIN)
