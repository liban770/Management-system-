# UniversityOS

UniversityOS is a modular Student Information System (SIS) and institutional operating platform for higher education, running on **Node.js (Express 5 + EJS)** with an in-memory demo dataset and the **Precision Academic Modernism** stylesheet (`static/css/app.css`).

## Features & Modules

| Module | Route | Capabilities |
| --- | --- | --- |
| **Dashboards & Companion** | `/`, `/companion/` | Role-aware dashboards (Admin/Staff with Chart.js analytics, Lecturer, Student) plus mobile companion and daily schedule views. |
| **Accounts & RBAC** | `/accounts/login/`, `/accounts/users/`, `/accounts/matrix/` | Session-based email login with lockout protection (5 failed attempts / 15-minute lockout), 12 institutional roles, scoped access (`global`, `faculty`, `department`), and a permissions matrix. |
| **Admissions** | `/admissions/`, `/admissions/apply/`, `/admissions/track/` | Public application portal and status tracker, staff review pipeline, document verification gate, state-machine transitions, and registrar enrollment into student records. |
| **Students & Digital ID** | `/students/`, `/students/digital-id/` | Role-scoped student directory with search/filters, CSV export, status transitions, and cryptographically attested Digital Academic ID cards with live bursar clearance. |
| **Academics & Registration** | `/academics/`, `/registration/`, `/timetable/` | Course catalog, prerequisites, term offerings, registration validation (capacity, prerequisites, timetable conflicts, financial holds), and weekly timetable matrix. |
| **Attendance & Examinations** | `/attendance/`, `/examinations/` | Attendance rates and audited post-entry corrections, four-step grade sheet workflow (**Draft → Submitted → Endorsed → Approved → Published**), student results, and official transcripts. |
| **Finance & Student Affairs** | `/finance/`, `/affairs/` | Institutional invoicing ledger, payment reconciliation with automatic hold clearance, student fee statements, and welfare/grievance/conduct case dockets. |
| **Document Verification** | `/verification/`, `/verification/public/` | SHA-256 anchored credentials, automatic superseding on re-issuance, revocation, tamper detection, W3C JSON-LD receipts (`/verification/receipt/<serial>.json`), and an immutable FERPA verification journal. |
| **Audit & Notifications** | `/audit/`, `/notifications/`, `/institution/` | Append-only audit log, unread notifications inbox, and institution structure overview. |

## Quick Start

```bash
npm install
npm run build
npm run dev
```

The server listens on `http://0.0.0.0:3000` (configurable via `PORT`).

## Demo Accounts

All seeded demo accounts use password **`Passw0rd!Uos1`** (and quick-fill buttons are available on `/accounts/login/`):

- `admin@uos.test` — University Administrator
- `superadmin@uos.test` — Super Administrator
- `registrar@uos.test` — Registrar
- `dean@uos.test` — Dean (Engineering & Technology)
- `hod@uos.test` — Head of Department (Software Engineering)
- `lecturer1@uos.test` / `lecturer2@uos.test` — Lecturers
- `admissions@uos.test` — Admissions Officer
- `affairs@uos.test` — Student Affairs Officer
- `finance@uos.test` — Finance Officer
- `amal@uos.test` — Student (cleared balance)
- `bilal@uos.test` — Student (overdue balance & active financial hold)

## Environment Variables

See `.env.example` for supported environment variables (`PORT`, `NODE_ENV`, `SESSION_SECRET`, `TIME_ZONE`).

## Project Structure

```text
.
├── server.js          # Express + EJS server listening on 0.0.0.0:3000
├── src/
│   ├── store.js       # In-memory institutional data store & domain services
│   ├── auth.js        # Session auth, lockout protection, RBAC & sidebar nav
│   └── routes.js      # Full Express router across all UniversityOS modules
├── views/             # EJS templates preserving Precision Academic Modernism
├── static/css/        # Global stylesheet (app.css)
├── design/            # Precision Academic Modernism design spec & mockups
└── package.json       # npm scripts (dev, build, start, lint)
```
