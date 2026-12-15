# UniversityOS — Enterprise University Management & Student Information System

**UniversityOS** is a full-stack, role-scoped Django 5.2 institutional management platform covering the entire student and academic lifecycle—from public admissions and course registration through timetabling, attendance, 4-stage examination workflows, bursar invoicing, student affairs case management, cryptographic credential verification, digital academic ID passes, and mobile companion portals.

---

## Core Modules (15 Django Apps)

| Module | Route Prefix | Key Capabilities |
| :--- | :--- | :--- |
| **`apps.core`** | `/`, `/companion/`, `/health/` | Role-tailored dashboards (Executive Staff, Lecturer, Student), Mobile Companion Dashboard, Mobile Daily Schedule, and DB health probe. |
| **`apps.accounts`** | `/accounts/` | Email authentication with brute-force lockout, scoped RBAC roles, user directory, and institutional Roles & Permissions Matrix. |
| **`apps.institutions`** | `/institution/` | Faculties, Departments, Academic Programs, Academic Years, Semesters, and configurable Institution Policy Profile. |
| **`apps.admissions`** | `/admissions/` | Public online application & status tracker, staged review workflow (`submitted → under_review → eligible → accepted`), document verification gate, and Registrar enrollment handoff. |
| **`apps.students`** | `/students/` | Scoped Student Directory, profile & status transition history, private permission-checked document uploads, CSV export, and **Digital Academic ID & Campus Pass** (`/students/digital-id/`). |
| **`apps.academics`** | `/academics/` | Course catalogue, prerequisites, locked active Curricula, and semester Course Offerings. |
| **`apps.registration`** | `/registration/` | Student & Staff course registration enforcing duplicates, prerequisites, capacity, timetable conflicts, credit load caps, registration windows, financial holds, and audit logs. |
| **`apps.timetable`** | `/timetable/` | Room, lecturer, and class-group conflict detection, working-hour/duration validation, and weekly schedule matrix. |
| **`apps.attendance`** | `/attendance/` | Session roster verification, configurable late/excused attendance rate calculations, and reason-enforced audit-preserving corrections. |
| **`apps.examinations`** | `/examinations/` | Assessment weighting & auto-calculation, 4-step Grade Sheet governance (`Draft → Submitted → Endorsed → Approved → Published`), post-publication Grade Amendments, GPA calculation, and Official Academic Transcript issuance. |
| **`apps.finance`** | `/finance/` | Fee structures, per-credit & batch invoicing, payment recording, auto-clearing Bursar financial holds, Student Fee Statements, and CSV ledger exports. |
| **`apps.affairs`** | `/affairs/` | Student Affairs Service Desk Workstation, multi-category triage queues, hardship micro-grant tracking, hearing scheduling, confidential Case Dossiers, and student self-service ticket portal. |
| **`apps.verification`** | `/verification/` | **Document Verification & Public Registry Ledger**—SHA-256 & Merkle-rooted credential sealing, public unauthenticated verifier (`/verification/public/`), tamper/revocation/supersession detection, W3C Verifiable Credential v2.0 JSON-LD receipts, and immutable FERPA 34 CFR §99.32 access journal. |
| **`apps.notifications`** | `/notifications/` | Deduplicated institutional notifications with unread badge counter. |
| **`apps.audit`** | `/audit/` | Immutable, append-only security and governance audit trail with request correlation IDs. |

---

## Quick Start (Local Development)

### Prerequisites
- Python 3.11+

### Setup & Run
```bash
# 1. Create and activate a virtual environment (recommended)
python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# macOS / Linux:
source .venv/bin/activate

# 2. Install dependencies
pip install -r requirements.txt

# 3. Apply database migrations and seed realistic demo data
python manage.py migrate
python manage.py seed_demo

# 4. Start the development server
python manage.py runserver
```

Visit **http://127.0.0.1:8000/** to sign in, **http://127.0.0.1:8000/admissions/apply/** for the public admissions portal, or **http://127.0.0.1:8000/verification/public/** for public credential verification.

---

## Demo Accounts

All seeded demo accounts share the development password: `Passw0rd!Uos1`

| Role | Email | Primary Workspace |
| :--- | :--- | :--- |
| Super Admin | `superadmin@uos.test` | Full system, Users & Audit Logs |
| University Admin | `admin@uos.test` | Executive Overview, Institution, Finance, Affairs, Verification |
| Registrar | `registrar@uos.test` | Admissions Enrollment, Students, Transcripts & Credential Registry |
| Dean | `dean@uos.test` | Faculty oversight, Grade Approvals, Student Affairs |
| Head of Department | `hod@uos.test` | Department courses, Grade Endorsements, Registration approvals |
| Lecturer | `lecturer1@uos.test`, `lecturer2@uos.test` | Teaching Portal, Attendance Rollcall, Grade Entry & Mobile Workstation |
| Admissions Officer | `admissions@uos.test` | Admissions Pipeline Review Board |
| Student Affairs Officer | `affairs@uos.test` | Welfare Service Desk & Case Dossiers |
| Finance Officer | `finance@uos.test` | Institutional Invoicing Ledger & Bursar Holds |
| Students | `amal@uos.test`, `bilal@uos.test`, `caasha@uos.test`, `deeq@uos.test`, `faduma@uos.test` | Student Portal, Mobile Companion, Digital ID, Fee Statement, Results |

---

## Production Deployment (Docker)

1. Copy `.env.example` to `.env` and set a strong 50+ character `DJANGO_SECRET_KEY`, `DJANGO_ALLOWED_HOSTS`, and PostgreSQL credentials.
2. Launch the stack:
```bash
docker compose up --build -d
```
3. Verify readiness:
```bash
curl http://127.0.0.1:8000/health/
```

---

## Testing & Verification

```bash
# Run Django system checks
python manage.py check

# Run full automated test suite (50+ unit, RBAC, workflow & smoke tests)
python manage.py test -v 2
```

> **Security Notes**
> - `AuditEvent` and `VerificationEvent` models enforce append-only immutability at the ORM layer.
> - Uploaded student documents are stored outside static roots in `MEDIA_ROOT` and served only through permission-checked views.
> - Production mode (`DJANGO_DEBUG=0`) automatically activates HSTS, secure session/CSRF cookies, SSL redirect, `X-Frame-Options: DENY`, and `nosniff`.
