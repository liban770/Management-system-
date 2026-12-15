"""Sidebar navigation, filtered by role. Hidden links are cosmetic; views enforce access."""
from apps.accounts.roles import *  # noqa

ALL = None

NAV = [
    {"section": "Overview", "items": [
        {"label": "Dashboard", "icon": "dashboard", "url": "core:dashboard", "roles": ALL, "prefix": "/"},
        {"label": "Mobile Companion", "icon": "smartphone", "url": "core:companion_home", "roles": (STUDENT, LECTURER, HOD, DEAN), "prefix": "/companion"},
    ]},
    {"section": "Academic Management", "items": [
        {"label": "Admissions", "icon": "how_to_reg", "url": "admissions:list", "roles": (ADMISSIONS, REGISTRAR, UNI_ADMIN), "prefix": "/admissions"},
        {"label": "Students", "icon": "school", "url": "students:list", "roles": (REGISTRAR, UNI_ADMIN, DEAN, HOD, STUDENT_AFFAIRS, LECTURER), "prefix": "/students"},
        {"label": "Academics", "icon": "menu_book", "url": "academics:course_list", "roles": (UNI_ADMIN, REGISTRAR, DEAN, HOD, LECTURER), "prefix": "/academics"},
        {"label": "Course Registration", "icon": "checklist", "url": "registration:home", "roles": (STUDENT, REGISTRAR, HOD, UNI_ADMIN, DEAN), "prefix": "/registration"},
        {"label": "Timetable", "icon": "calendar_month", "url": "timetable:view", "roles": ALL, "prefix": "/timetable"},
        {"label": "Attendance", "icon": "fact_check", "url": "attendance:home", "roles": (STUDENT, LECTURER, HOD, DEAN, REGISTRAR, STUDENT_AFFAIRS, UNI_ADMIN), "prefix": "/attendance"},
        {"label": "Examinations & Results", "icon": "assignment_turned_in", "url": "examinations:list", "roles": (LECTURER, HOD, DEAN, REGISTRAR, UNI_ADMIN), "prefix": "/examinations"},
        {"label": "My Results", "icon": "grade", "url": "examinations:my_results", "roles": (STUDENT,), "prefix": "/examinations/my-results"},
        {"label": "Academic Transcripts", "icon": "verified_user", "url": "examinations:transcript_default", "roles": (STUDENT, REGISTRAR, UNI_ADMIN, DEAN, HOD), "prefix": "/examinations/transcript"},
        {"label": "Document Verification", "icon": "fingerprint", "url": "verification:ledger", "roles": (STUDENT, REGISTRAR, UNI_ADMIN, SUPER_ADMIN, DEAN, HOD), "prefix": "/verification"},
        {"label": "Grade Amendments", "icon": "edit_note", "url": "examinations:amendment_list", "roles": (LECTURER, HOD, DEAN, REGISTRAR, UNI_ADMIN), "prefix": "/examinations/amendments"},
        {"label": "Digital Academic ID", "icon": "badge", "url": "students:my_digital_id", "roles": (STUDENT,), "prefix": "/students/digital-id"},
        {"label": "Fee Statement & Billing", "icon": "receipt_long", "url": "finance:my_statement", "roles": (STUDENT,), "prefix": "/finance/my-statement"},
        {"label": "Welfare & Grievances", "icon": "support_agent", "url": "affairs:my_cases", "roles": (STUDENT,), "prefix": "/affairs/my-cases"},
    ]},
    {"section": "Administration", "items": [
        {"label": "Student Affairs", "icon": "diversity_3", "url": "affairs:ledger", "roles": (STUDENT_AFFAIRS, UNI_ADMIN, DEAN, SUPER_ADMIN), "prefix": "/affairs"},
        {"label": "Finance & Invoicing", "icon": "payments", "url": "finance:ledger", "roles": (FINANCE, UNI_ADMIN, SUPER_ADMIN), "prefix": "/finance"},
        {"label": "Institution", "icon": "account_balance", "url": "institutions:faculty_list", "roles": (UNI_ADMIN, SUPER_ADMIN), "prefix": "/institution"},
        {"label": "Users & Roles", "icon": "admin_panel_settings", "url": "accounts:user_list", "roles": (UNI_ADMIN, SUPER_ADMIN), "prefix": "/accounts/users"},
        {"label": "Permission Matrix", "icon": "grid_view", "url": "accounts:matrix", "roles": (UNI_ADMIN, SUPER_ADMIN), "prefix": "/accounts/matrix"},
        {"label": "Audit Logs", "icon": "receipt_long", "url": "audit:list", "roles": (UNI_ADMIN, SUPER_ADMIN), "prefix": "/audit"},
    ]},
]


def nav_for(user, path):
    out = []
    for sec in NAV:
        items = []
        for it in sec["items"]:
            if it["roles"] is None or user.has_role(*it["roles"]):
                active = path == "/" if it["prefix"] == "/" else path.startswith(it["prefix"])
                items.append({**it, "active": active})
        if items:
            out.append({"section": sec["section"], "items": items})
    return out
