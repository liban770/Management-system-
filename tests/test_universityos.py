from datetime import time
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from apps.academics.models import CourseOffering, Curriculum
from apps.accounts.models import User
from apps.admissions.models import Applicant
from apps.admissions.services import enroll, transition
from apps.attendance.models import AttendanceRecord
from apps.attendance.services import compute_rate
from apps.audit.models import AuditEvent
from apps.institutions.models import InstitutionProfile
from apps.registration import services as reg
from apps.registration.models import CourseRegistration
from apps.students.models import Student
from apps.timetable.models import ClassSession, Room
from apps.timetable.services import find_conflicts

PW = "Passw0rd!Uos1"


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo", verbosity=0)

    def u(self, n):
        return User.objects.get(email=f"{n}@uos.test")

    def login(self, name):
        self.client.logout()
        self.assertTrue(self.client.login(username=f"{name}@uos.test", password=PW))

    def stu(self, name):
        return Student.objects.get(user__email=f"{name}@uos.test")

    def off(self, code):
        return CourseOffering.objects.get(course__code=code)


class RegistrationRules(Base):
    def test_duplicate_blocked(self):
        s, o = self.stu("amal"), self.off("MTH101")  # already registered by seed
        errs = [c for c, _ in reg.validate(s, o)]
        self.assertIn("duplicate", errs)

    def test_prerequisite_enforced_and_satisfied(self):
        o = self.off("CS102")
        self.assertIn("prereq", [c for c, _ in reg.validate(self.stu("bilal"), o)])
        self.assertNotIn("prereq", [c for c, _ in reg.validate(self.stu("amal"), o)])

    def test_capacity_and_override_requires_reason(self):
        o = self.off("CS101")  # capacity 4, 3 taken
        reg.register(self.stu("faduma"), o, self.u("faduma"))
        with self.assertRaises(ValidationError):
            reg.register(self.stu("amal"), o, self.u("amal"))  # amal already passed CS101 -> also blocked; check capacity explicitly
        errs = [c for c, _ in reg.validate(self.stu("deeq"), o)]
        self.assertIn("duplicate", errs)
        # capacity override needs a reason
        self.assertIn("capacity", [c for c, _ in reg.validate(self.stu("amal"), o)])
        with self.assertRaises(ValidationError):
            reg.register(self.stu("amal"), o, self.u("registrar"), overrides={"capacity"})

    def test_timetable_conflict_blocks_registration(self):
        s = self.stu("caasha")  # in CS101 Mon 08-10
        other = CourseOffering.objects.create(course=self.off("SE210").course, semester=self.off("CS101").semester, class_group="B", capacity=10, status="open")
        ClassSession.objects.create(offering=other, day_of_week=0, start_time=time(9), end_time=time(11), room=Room.objects.first())
        self.assertIn("timetable", [c for c, _ in reg.validate(s, other)])

    def test_drop_keeps_history(self):
        r = CourseRegistration.objects.get(student=self.stu("amal"), offering=self.off("MTH101"))
        reg.drop(r, self.u("amal"))
        r.refresh_from_db()
        self.assertEqual(r.status, "dropped")
        self.assertTrue(r.logs.filter(action="drop").exists())
        # can re-register after drop (unique constraint only covers live rows)
        reg.register(self.stu("amal"), r.offering, self.u("amal"))

    def test_closed_registration_window(self):
        o = self.off("CS102")
        sem = o.semester
        sem.status = "completed"
        sem.save()
        self.assertIn("window", [c for c, _ in reg.validate(self.stu("amal"), o)])

    def test_credit_load_limit(self):
        p = InstitutionProfile.get()
        p.max_credit_load = 3
        p.save()
        self.assertIn("load", [c for c, _ in reg.validate(self.stu("amal"), self.off("CS102"))])

    def test_approval_policy_creates_pending(self):
        p = InstitutionProfile.get()
        p.registration_approval = "registrar"
        p.save()
        r = reg.register(self.stu("amal"), self.off("CS102"), self.u("amal"))
        self.assertEqual(r.status, "pending")
        reg.decide(r, self.u("registrar"), True)
        r.refresh_from_db()
        self.assertEqual(r.status, "registered")


class TimetableRules(Base):
    def test_room_lecturer_group_conflicts(self):
        o = self.off("CS102")  # lecturer1
        room = ClassSession.objects.get(offering=self.off("CS101"), day_of_week=0).room
        msgs = " ".join(find_conflicts(o, 0, time(9), time(10), room))
        self.assertIn("Room", msgs)
        self.assertIn("Lecturer", msgs)

    def test_working_hours_and_duration(self):
        o, room = self.off("SE201"), Room.objects.last()
        self.assertTrue(find_conflicts(o, 1, time(5), time(7), room))
        self.assertTrue(find_conflicts(o, 1, time(10), time(10, 10), room))
        self.assertFalse(find_conflicts(o, 1, time(14), time(16), room))


class AttendanceRules(Base):
    def test_rate_and_policy(self):
        s, o = self.stu("bilal"), self.off("CS101")  # absent, absent, present, late
        info = compute_rate(s, o)
        self.assertEqual(info["rate"], Decimal("50.0"))  # late counts as attended by default
        self.assertTrue(info["below"])
        p = InstitutionProfile.get()
        p.late_policy = "absent"
        p.save()
        self.assertEqual(compute_rate(s, o)["rate"], Decimal("25.0"))
        d = compute_rate(self.stu("deeq"), o)  # excused excluded: 3/3
        self.assertEqual(d["rate"], Decimal("100.0"))

    def test_correction_preserves_original(self):
        self.login("lecturer1")
        rec = AttendanceRecord.objects.filter(student=self.stu("bilal")).first()
        resp = self.client.post(reverse("attendance:session", args=[rec.session_id]),
                                {"correct": "1", "record": rec.pk, "new_status": "excused", "reason": "Medical note"})
        rec.refresh_from_db()
        self.assertEqual(rec.status, "excused")
        self.assertEqual(rec.corrections.get().old_status, "absent")

    def test_correction_requires_reason(self):
        self.login("lecturer1")
        rec = AttendanceRecord.objects.filter(student=self.stu("bilal")).first()
        old = rec.status
        self.client.post(reverse("attendance:session", args=[rec.session_id]), {"correct": "1", "record": rec.pk, "new_status": "present", "reason": ""})
        rec.refresh_from_db()
        self.assertEqual(rec.status, old)


class AdmissionRules(Base):
    def test_cannot_skip_workflow(self):
        a = Applicant.objects.get(status="submitted")
        with self.assertRaises(ValidationError):
            transition(a, "accepted", self.u("admissions"), "x")

    def test_accept_needs_verified_documents_and_enroll_is_separate(self):
        a = Applicant.objects.get(full_name="Idil Guled")  # under_review
        transition(a, "eligible", self.u("admissions"))
        with self.assertRaises(ValidationError):
            transition(a, "accepted", self.u("admissions"), "ok")
        a.documents_verified = True
        a.save()
        transition(a, "accepted", self.u("admissions"), "meets requirements")
        self.assertFalse(Student.objects.filter(user__email=a.email).exists())  # accepted != enrolled
        s = enroll(a, self.u("registrar"))
        self.assertEqual(s.enrollment_status, "enrolled")
        self.assertTrue(s.student_number)
        self.assertTrue(AuditEvent.objects.filter(action="admission.enroll").exists())

    def test_enroll_requires_accepted(self):
        with self.assertRaises(ValidationError):
            enroll(Applicant.objects.get(status="submitted"), self.u("registrar"))


class Integrity(Base):
    def test_audit_is_immutable(self):
        reg.drop(CourseRegistration.objects.first(), self.u("registrar"), staff=True)
        e = AuditEvent.objects.first()
        with self.assertRaises(RuntimeError):
            e.save()
        with self.assertRaises(RuntimeError):
            e.delete()
        with self.assertRaises(RuntimeError):
            AuditEvent.objects.all().delete()
        with self.assertRaises(RuntimeError):
            AuditEvent.objects.all().update(action="x")

    def test_student_withdrawal_drops_registrations(self):
        from apps.students.services import change_status
        s = self.stu("bilal")
        change_status(s, "withdrawn", self.u("registrar"), "Personal reasons")
        self.assertFalse(s.registrations.filter(status__in=["pending", "registered"]).exists())
        with self.assertRaises(ValidationError):
            change_status(s, "active", self.u("registrar"), "")  # withdrawal is final

    def test_curriculum_in_use_is_locked(self):
        self.login("registrar")
        cur = Curriculum.objects.get(program__code="BSE")
        n = cur.courses.count()
        from apps.academics.models import Course
        c = Course.objects.get(code="BUS101")
        self.client.post(reverse("academics:curriculum_detail", args=[cur.pk]), {"course": c.pk, "recommended_semester": 1, "course_type": "core", "required": "on"})
        self.assertEqual(cur.courses.count(), n)


class PermissionTests(Base):
    def test_student_cannot_reach_staff_areas(self):
        self.login("amal")
        for name in ["audit:list", "admissions:list", "accounts:user_list", "institutions:faculty_list", "students:list",
                     "timetable:session_list", "accounts:matrix"]:
            self.assertEqual(self.client.get(reverse(name)).status_code, 403, name)

    def test_student_cannot_view_other_student(self):
        self.login("amal")
        other = self.stu("bilal")
        self.assertEqual(self.client.get(reverse("students:detail", args=[other.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("students:detail", args=[self.stu("amal").pk])).status_code, 200)

    def test_lecturer_cannot_open_unrelated_attendance(self):
        self.login("lecturer2")
        self.assertEqual(self.client.get(reverse("attendance:offering", args=[self.off("CS101").pk])).status_code, 403)
        self.login("lecturer1")
        self.assertEqual(self.client.get(reverse("attendance:offering", args=[self.off("CS101").pk])).status_code, 200)

    def test_lecturer_only_sees_own_students(self):
        self.login("lecturer2")  # teaches MTH101 + SE201
        resp = self.client.get(reverse("students:list"))
        names = {s.user.email for s in resp.context["page"]}
        self.assertEqual(names, {"amal@uos.test", "bilal@uos.test"})

    def test_finance_cannot_use_academic_pages(self):
        self.login("finance")
        for name in ["students:list", "attendance:home", "registration:home", "academics:course_list"]:
            self.assertEqual(self.client.get(reverse(name)).status_code, 403, name)

    def test_hod_scoped_to_department(self):
        self.login("hod")
        resp = self.client.get(reverse("academics:course_list"))
        codes = {c.code for c in resp.context["page"]}
        self.assertIn("SE201", codes)
        self.assertNotIn("BUS101", codes)

    def test_student_cannot_register_for_someone_else_via_post(self):
        self.login("amal")
        # registering endpoint always binds to the authenticated student; unknown offering -> 404
        self.assertEqual(self.client.post(reverse("registration:register", args=[9999])).status_code, 404)

    def test_export_restricted_and_logged(self):
        self.login("lecturer1")
        self.assertEqual(self.client.get(reverse("students:export")).status_code, 403)
        self.login("registrar")
        self.assertEqual(self.client.get(reverse("students:export")).status_code, 200)
        self.assertTrue(AuditEvent.objects.filter(action="export.students").exists())

    def test_disabled_user_loses_access(self):
        self.login("amal")
        u = self.u("amal")
        u.is_active = False
        u.save()
        self.assertEqual(self.client.get(reverse("core:dashboard")).status_code, 302)  # session no longer valid

    def test_anonymous_redirected(self):
        self.client.logout()
        self.assertEqual(self.client.get("/").status_code, 302)
        self.assertEqual(self.client.get(reverse("admissions:apply")).status_code, 200)  # public portal


class PageSmoke(Base):
    PAGES = {
        "admin": ["core:dashboard", "accounts:user_list", "accounts:matrix", "audit:list", "institutions:faculty_list", "institutions:department_list",
                  "institutions:program_list", "institutions:year_list", "institutions:semester_list", "institutions:profile", "institutions:faculty_create",
                  "admissions:list", "students:list", "academics:course_list", "academics:offering_list", "academics:curriculum_list",
                  "registration:home", "timetable:view", "timetable:session_list", "timetable:session_create", "timetable:room_list", "attendance:home",
                  "notifications:list", "finance:ledger", "affairs:ledger", "verification:ledger", "verification:issue"],
        "registrar": ["core:dashboard", "admissions:list", "admissions:create", "students:list", "registration:home", "attendance:home", "academics:course_create",
                      "verification:ledger", "verification:issue"],
        "finance": ["core:dashboard", "finance:ledger", "finance:batch_bill"],
        "lecturer1": ["core:dashboard", "core:companion_home", "core:companion_schedule", "attendance:home", "timetable:view", "students:list", "academics:offering_list"],
        "amal": ["core:dashboard", "core:companion_home", "core:companion_schedule", "registration:home", "registration:summary", "timetable:view", "attendance:home",
                 "notifications:list", "finance:my_statement", "affairs:my_cases", "verification:ledger", "students:my_digital_id"],
        "dean": ["core:dashboard", "students:list", "academics:course_list", "attendance:home"],
        "hod": ["core:dashboard", "registration:home", "students:list", "timetable:session_list"],
        "affairs": ["core:dashboard", "students:list", "attendance:home", "affairs:ledger", "affairs:case_create"],
        "superadmin": ["core:dashboard", "accounts:user_list", "audit:list"],
    }

    def test_pages_render(self):
        for who, names in self.PAGES.items():
            self.login(who)
            for n in names:
                r = self.client.get(reverse(n))
                self.assertEqual(r.status_code, 200, f"{who} {n}")

    def test_detail_pages(self):
        self.login("registrar")
        s = self.stu("bilal")
        a = Applicant.objects.first()
        cur = Curriculum.objects.first()
        for url in [reverse("students:detail", args=[s.pk]), reverse("admissions:detail", args=[a.pk]), reverse("academics:curriculum_detail", args=[cur.pk]),
                    reverse("attendance:offering", args=[self.off("CS101").pk]), reverse("attendance:session", args=[AttendanceRecord.objects.first().session_id])]:
            self.assertEqual(self.client.get(url).status_code, 200, url)
        self.login("admin")
        self.assertEqual(self.client.get(reverse("accounts:user_detail", args=[self.u("amal").pk])).status_code, 200)

    def test_login_flow_and_lockout(self):
        self.client.logout()
        for _ in range(5):
            self.client.post(reverse("accounts:login"), {"username": "amal@uos.test", "password": "wrong"})
        resp = self.client.post(reverse("accounts:login"), {"username": "amal@uos.test", "password": PW})
        self.assertEqual(resp.status_code, 200)  # locked out even with the right password
        self.assertContains(resp, "Too many failed attempts")


class ExaminationTests(Base):
    def test_grade_calculation_and_band_assignment(self):
        from decimal import Decimal
        from apps.examinations.models import Assessment, AssessmentResult, GradeSheet
        from apps.examinations.services import evaluate_grade_sheet, sync_calculated_grades

        o = self.off("CS101")
        # Evaluate CS101 data seeded
        data = evaluate_grade_sheet(o)
        self.assertEqual(data["total_weight"], Decimal("100.00"))
        self.assertEqual(data["total_candidates"], 3)
        self.assertIsNotNone(data["class_avg"])
        self.assertEqual(data["errors_count"], 0)

        # Sync calculated grades
        sync_calculated_grades(o, self.u("lecturer1"))
        sheet = GradeSheet.objects.get(offering=o)
        self.assertEqual(sheet.grades.count(), 3)
        for g in sheet.grades.all():
            self.assertTrue(g.letter_grade in ["A", "B+", "B", "C+", "C", "D", "F"])

    def test_grade_sheet_4_step_workflow(self):
        from apps.examinations.models import GradeSheet
        from apps.examinations.services import submit_to_hod, endorse_by_hod, approve_by_dean, publish_results
        from apps.students.models import CourseCompletion

        o = self.off("CS101")
        sheet, _ = GradeSheet.objects.get_or_create(offering=o)
        self.assertEqual(sheet.status, GradeSheet.Status.DRAFT)

        # Step 1: Lecturer submits to HOD
        submit_to_hod(sheet, self.u("lecturer1"))
        self.assertEqual(sheet.status, GradeSheet.Status.SUBMITTED)

        # Step 2: HOD endorses
        endorse_by_hod(sheet, self.u("hod"))
        self.assertEqual(sheet.status, GradeSheet.Status.ENDORSED)

        # Step 3: Dean approves
        approve_by_dean(sheet, self.u("dean"))
        self.assertEqual(sheet.status, GradeSheet.Status.APPROVED)

        # Step 4: Registrar publishes
        publish_results(sheet, self.u("registrar"))
        self.assertEqual(sheet.status, GradeSheet.Status.PUBLISHED)

        # Published grades generate CourseCompletion records
        for scg in sheet.grades.all():
            self.assertTrue(scg.is_published)
            self.assertTrue(CourseCompletion.objects.filter(student=scg.student, course=o.course).exists())

    def test_post_publication_amendment(self):
        from decimal import Decimal
        from apps.examinations.models import GradeSheet, GradeAmendment
        from apps.examinations.services import request_grade_amendment, decide_grade_amendment, publish_results

        o = self.off("CS101")
        sheet, _ = GradeSheet.objects.get_or_create(offering=o)
        sheet.status = GradeSheet.Status.APPROVED
        sheet.save()
        publish_results(sheet, self.u("registrar"))
        self.assertEqual(sheet.status, GradeSheet.Status.PUBLISHED)

        cg = sheet.grades.first()
        old_grade = cg.letter_grade
        # Lecturer requests amendment
        amend = request_grade_amendment(cg, Decimal("98.00"), "Calculation clerical correction verified.", self.u("lecturer1"))
        self.assertEqual(amend.status, GradeAmendment.Status.PENDING)

        # Dean/Registrar approves
        decide_grade_amendment(amend, approved=True, approved_by=self.u("registrar"))
        cg.refresh_from_db()
        self.assertEqual(cg.total_score, Decimal("98.00"))
        self.assertEqual(cg.letter_grade, "A")

    def test_examination_views_and_permissions(self):
        from apps.examinations.models import GradeSheet

        # Student viewing own results and transcript
        self.login("amal")
        self.assertEqual(self.client.get(reverse("examinations:my_results")).status_code, 200)
        self.assertEqual(self.client.get(reverse("examinations:transcript_default")).status_code, 200)

        # Student cannot access staff grade entry sheet
        o = self.off("CS101")
        sheet = GradeSheet.objects.get(offering=o)
        self.assertEqual(self.client.get(reverse("examinations:sheet_detail", args=[sheet.pk])).status_code, 403)

        # Lecturer who teaches CS101 can view and edit sheet
        self.login("lecturer1")
        self.assertEqual(self.client.get(reverse("examinations:sheet_detail", args=[sheet.pk])).status_code, 200)

        # Registrar can view transcript issuance
        self.login("registrar")
        s = self.stu("amal")
        self.assertEqual(self.client.get(reverse("examinations:transcript_view", args=[s.pk])).status_code, 200)


class FinanceTests(Base):
    def test_student_balance_and_invoice_calculation(self):
        from decimal import Decimal
        from apps.finance.services import calculate_student_balance

        # Amal: fully settled in demo seed
        amal_bal = calculate_student_balance(self.stu("amal"))
        self.assertEqual(amal_bal["current_balance"], Decimal("0.00"))
        self.assertEqual(amal_bal["cumulative_billed"], amal_bal["total_settled"])
        self.assertFalse(amal_bal["has_financial_hold"])

        # Bilal: partial payment, overdue remainder and hold active
        bilal_bal = calculate_student_balance(self.stu("bilal"))
        self.assertGreater(bilal_bal["current_balance"], Decimal("0.00"))
        self.assertTrue(bilal_bal["has_financial_hold"])
        self.assertGreater(bilal_bal["overdue_amount"], Decimal("0.00"))

    def test_record_payment_settles_invoice_and_clears_hold(self):
        from decimal import Decimal
        from apps.finance.models import Invoice, Payment
        from apps.finance.services import calculate_student_balance, record_payment

        bilal = self.stu("bilal")
        bal_before = calculate_student_balance(bilal)
        rem = bal_before["current_balance"]
        self.assertTrue(rem > Decimal("0.00"))
        self.assertTrue(bilal.financial_hold)

        # Clear remaining balance
        pay = record_payment(
            student=bilal,
            amount=rem,
            method=Payment.Method.WIRE,
            ref="WIRE-FINAL-990",
            user=self.u("finance")
        )
        self.assertEqual(pay.status, Payment.Status.CLEARED)

        # Confirm balance is now zero and financial hold is auto-cleared
        bilal.refresh_from_db()
        bal_after = calculate_student_balance(bilal)
        self.assertEqual(bal_after["current_balance"], Decimal("0.00"))
        self.assertFalse(bilal.financial_hold)
        self.assertFalse(bal_after["has_financial_hold"])

    def test_financial_hold_blocks_registration_when_policy_enabled(self):
        from apps.institutions.models import InstitutionProfile
        from apps.registration import services as reg

        p = InstitutionProfile.get()
        p.block_registration_on_hold = True
        p.save()

        # Bilal has active financial hold
        bilal = self.stu("bilal")
        self.assertTrue(bilal.financial_hold)
        errs = [code for code, _ in reg.validate(bilal, self.off("CS102"))]
        self.assertIn("financial", errs)

    def test_finance_views_and_access_controls(self):
        # Finance officer accesses ledger, CSV export, and student statement
        self.login("finance")
        self.assertEqual(self.client.get(reverse("finance:ledger")).status_code, 200)
        self.assertEqual(self.client.get(reverse("finance:export_csv")).status_code, 200)
        s = self.stu("amal")
        self.assertEqual(self.client.get(reverse("finance:student_statement", args=[s.pk])).status_code, 200)

        # Student accesses own statement and billing portal
        self.login("amal")
        self.assertEqual(self.client.get(reverse("finance:my_statement")).status_code, 200)
        self.assertEqual(self.client.get(reverse("finance:student_statement", args=[s.pk])).status_code, 200)

        # Student cannot access administrative ledger or export
        self.assertEqual(self.client.get(reverse("finance:export_csv")).status_code, 403)
        # Student cannot view another student's fee statement
        other = self.stu("bilal")
        self.assertEqual(self.client.get(reverse("finance:student_statement", args=[other.pk])).status_code, 403)


class AffairsTests(Base):
    def test_case_lifecycle_grants_and_kpis(self):
        from apps.affairs.models import AffairsCase, CaseNote
        from apps.affairs.services import add_case_note, create_case, get_affairs_kpis, update_case_status

        officer = self.u("affairs")
        amal = self.stu("amal")

        case = create_case(
            student=amal,
            category=AffairsCase.Category.WELFARE,
            subject="Laptop Repair Emergency Assistance",
            description="Hardware failure prior to capstone submission.",
            priority=AffairsCase.Priority.P2,
            requested_relief="$250 hardware voucher",
            user=amal.user,
        )
        self.assertTrue(case.case_number.startswith("CAS-"))
        self.assertEqual(case.status, AffairsCase.Status.SUBMITTED)

        update_case_status(
            case=case,
            status=AffairsCase.Status.RESOLVED,
            user=officer,
            summary="Approved emergency IT voucher.",
            grant_amount=Decimal("250.00"),
            assigned_to=officer,
        )
        case.refresh_from_db()
        self.assertEqual(case.status, AffairsCase.Status.RESOLVED)
        self.assertEqual(case.grant_amount_approved, Decimal("250.00"))
        self.assertIsNotNone(case.resolved_at)
        self.assertTrue(case.notes.filter(note_type=CaseNote.NoteType.DECISION).exists())

        note = add_case_note(case, "Voucher collected at Student Center.", CaseNote.NoteType.STUDENT_COMMUNICATION, officer)
        self.assertEqual(note.case_id, case.pk)

        kpis = get_affairs_kpis()
        self.assertGreaterEqual(kpis["welfare_grants_total"], Decimal("700.00"))

    def test_affairs_dossier_and_access_controls(self):
        from apps.affairs.models import AffairsCase

        bilal_case = AffairsCase.objects.filter(student=self.stu("bilal")).first()
        self.assertIsNotNone(bilal_case)

        # Affairs officer (no student_profile) can inspect dossier, add note, and export CSV
        self.login("affairs")
        self.assertEqual(self.client.get(reverse("affairs:case_dossier", args=[bilal_case.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse("affairs:export_csv")).status_code, 200)
        self.assertTrue(AuditEvent.objects.filter(action="export.affairs_ledger").exists())

        # Owner student can inspect own dossier
        self.login("bilal")
        self.assertEqual(self.client.get(reverse("affairs:case_dossier", args=[bilal_case.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse("affairs:ledger")).status_code, 302)

        # Different student cannot inspect Bilal's confidential dossier
        self.login("amal")
        self.assertEqual(self.client.get(reverse("affairs:case_dossier", args=[bilal_case.pk])).status_code, 403)
        self.assertEqual(self.client.get(reverse("affairs:export_csv")).status_code, 403)

        # Unrelated staff (finance) cannot access affairs ledger or dossier
        self.login("finance")
        self.assertEqual(self.client.get(reverse("affairs:ledger")).status_code, 403)
        self.assertEqual(self.client.get(reverse("affairs:case_dossier", args=[bilal_case.pk])).status_code, 403)


class VerificationTests(Base):
    def test_issue_supersede_verify_and_immutability(self):
        from apps.verification.models import IssuedCredential, VerificationEvent
        from apps.verification.services import issue_credential, verify_credential

        registrar = self.u("registrar")
        bilal = self.stu("bilal")

        c1 = issue_credential(bilal, IssuedCredential.CredentialType.DEGREE, issued_by=registrar, recipient_name="Employer A")
        self.assertEqual(c1.status, IssuedCredential.Status.VERIFIED)
        self.assertEqual(len(c1.document_hash), 64)

        c2 = issue_credential(bilal, IssuedCredential.CredentialType.DEGREE, issued_by=registrar, recipient_name="Employer B")
        c1.refresh_from_db()
        self.assertEqual(c1.status, IssuedCredential.Status.SUPERSEDED)
        self.assertEqual(c1.superseded_by_id, c2.pk)

        res_valid = verify_credential(c2.serial_number, requester_name="Employer B", requester_category=VerificationEvent.RequesterCategory.EMPLOYER)
        self.assertTrue(res_valid["is_authentic"])
        self.assertEqual(res_valid["status"], VerificationEvent.ResultStatus.VERIFIED)

        res_old = verify_credential(c1.serial_number)
        self.assertFalse(res_old["is_authentic"])
        self.assertEqual(res_old["status"], VerificationEvent.ResultStatus.SUPERSEDED)

        # FERPA journal entries cannot be mutated
        ev = res_valid["event"]
        with self.assertRaises(RuntimeError):
            ev.requester_name = "Tampered"
            ev.save()

    def test_tamper_detection_and_revocation(self):
        from apps.verification.models import IssuedCredential, VerificationEvent
        from apps.verification.services import revoke_credential, verify_credential

        cred = IssuedCredential.objects.filter(status=IssuedCredential.Status.VERIFIED).first()
        tampered = verify_credential(f"{cred.serial_number}-SHA256:0xdeadbeef00000000")
        self.assertEqual(tampered["status"], VerificationEvent.ResultStatus.TAMPERED)
        self.assertTrue(tampered["tamper_detected"])

        # Revocation requires reason
        with self.assertRaises(ValidationError):
            revoke_credential(cred, self.u("registrar"), "")

        revoke_credential(cred, self.u("registrar"), "Clerical grade update pending re-issuance")
        cred.refresh_from_db()
        self.assertEqual(cred.status, IssuedCredential.Status.REVOKED)
        self.assertTrue(AuditEvent.objects.filter(action="credential.revoked").exists())

        res_revoked = verify_credential(cred.serial_number)
        self.assertEqual(res_revoked["status"], VerificationEvent.ResultStatus.REVOKED)

    def test_transcript_issuance_anchors_credential(self):
        from apps.verification.models import IssuedCredential

        self.login("registrar")
        bilal = self.stu("bilal")
        before = IssuedCredential.objects.filter(student=bilal, credential_type=IssuedCredential.CredentialType.TRANSCRIPT).count()
        resp = self.client.post(reverse("examinations:transcript_view", args=[bilal.pk]), {"sign_and_issue": "1"})
        self.assertEqual(resp.status_code, 302)
        after = IssuedCredential.objects.filter(student=bilal, credential_type=IssuedCredential.CredentialType.TRANSCRIPT).count()
        self.assertEqual(after, before + 1)

    def test_public_portal_receipt_and_permissions(self):
        from apps.verification.models import IssuedCredential, VerificationEvent

        cred = IssuedCredential.objects.filter(status=IssuedCredential.Status.VERIFIED).first()

        # Anonymous public verifier works and records FERPA event
        self.client.logout()
        before_events = VerificationEvent.objects.count()
        resp = self.client.post(
            reverse("verification:public_portal"),
            {"q": cred.serial_number, "requester_name": "Acme Corp HR", "requester_category": "employer"},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Authentic")
        self.assertEqual(VerificationEvent.objects.count(), before_events + 1)

        # W3C JSON-LD receipt endpoint returns valid JSON
        r_json = self.client.get(reverse("verification:receipt_json", args=[cred.serial_number]))
        self.assertEqual(r_json.status_code, 200)
        data = r_json.json()
        self.assertEqual(data["id"], f"urn:uos:credential:{cred.serial_number}")
        self.assertIn("proof", data)

        # Student cannot issue, revoke, or export verification audit log
        self.login("amal")
        self.assertEqual(self.client.get(reverse("verification:issue")).status_code, 403)
        self.assertEqual(self.client.get(reverse("verification:export_csv")).status_code, 403)
        self.assertEqual(self.client.post(reverse("verification:revoke", args=[cred.pk]), {"reason": "x"}).status_code, 403)

        # Finance officer cannot access internal verification ledger
        self.login("finance")
        self.assertEqual(self.client.get(reverse("verification:ledger")).status_code, 403)

        # Registrar can export CSV and audit event is recorded
        self.login("registrar")
        self.assertEqual(self.client.get(reverse("verification:export_csv")).status_code, 200)
        self.assertTrue(AuditEvent.objects.filter(action="export.verification_ledger").exists())


class DigitalIdTests(Base):
    def test_digital_id_permissions_and_financial_hold_indicator(self):
        amal = self.stu("amal")
        bilal = self.stu("bilal")

        # Amal sees own digital ID with cleared bursar status
        self.login("amal")
        resp = self.client.get(reverse("students:my_digital_id"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, amal.student_number)
        self.assertContains(resp, "Cleared")
        # Amal cannot open Bilal's digital ID
        self.assertEqual(self.client.get(reverse("students:digital_id", args=[bilal.pk])).status_code, 404)

        # Bilal sees Financial Hold on digital ID
        self.login("bilal")
        resp_b = self.client.get(reverse("students:my_digital_id"))
        self.assertEqual(resp_b.status_code, 200)
        self.assertContains(resp_b, "Financial Hold")

        # Registrar can view any student's digital ID
        self.login("registrar")
        self.assertEqual(self.client.get(reverse("students:digital_id", args=[bilal.pk])).status_code, 200)


class CompanionTests(Base):
    def test_anonymous_redirected_from_companion(self):
        self.client.logout()
        self.assertEqual(self.client.get(reverse("core:companion_home")).status_code, 302)
        self.assertEqual(self.client.get(reverse("core:companion_schedule")).status_code, 302)

    def test_student_companion_and_schedule_modes(self):
        self.login("amal")
        resp = self.client.get(reverse("core:companion_home"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Student Mobile Companion")
        self.assertContains(resp, "Cumul. GPA")

        # Day filter and exams mode both render cleanly
        r_mon = self.client.get(reverse("core:companion_schedule") + "?day=0")
        self.assertEqual(r_mon.status_code, 200)
        self.assertContains(r_mon, "Monday Sessions")

        r_exams = self.client.get(reverse("core:companion_schedule") + "?day=0&mode=exams")
        self.assertEqual(r_exams.status_code, 200)
        self.assertContains(r_exams, "Grade Sheets")

    def test_lecturer_mobile_workstation_and_schedule(self):
        self.login("lecturer1")
        resp = self.client.get(reverse("core:companion_home"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Lecturer Mobile Workstation")
        self.assertContains(resp, "Priority Action Queue")

        r_sched = self.client.get(reverse("core:companion_schedule") + "?day=0")
        self.assertEqual(r_sched.status_code, 200)
        self.assertContains(r_sched, "CS101")


class HealthAndSystemTests(Base):
    def test_health_endpoint_reports_database_ok(self):
        self.client.logout()
        resp = self.client.get(reverse("core:health"))
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["status"], "ok")
        self.assertEqual(data["database"], "connected")





