"""Create demo data: roles, institution structure, users for every role, courses, offerings, students.

Usage: python manage.py seed_demo
All demo accounts use the password printed at the end. NEVER run this against production.
"""
from datetime import date, time, timedelta

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from apps.academics.models import Course, CourseOffering, CoursePrerequisite, Curriculum, CurriculumCourse
from apps.accounts import roles as R
from apps.accounts.models import Role, User, UserRole
from apps.admissions.models import Applicant, ApplicationHistory
from apps.attendance.models import AttendanceRecord, AttendanceSession
from apps.institutions.models import AcademicProgram, AcademicYear, Department, Faculty, InstitutionProfile, Semester
from apps.registration.models import CourseRegistration
from apps.students.models import CourseCompletion, Enrollment, Student, StudentStatusHistory
from apps.timetable.models import ClassSession, Room

PASSWORD = "Passw0rd!Uos1"


class Command(BaseCommand):
    help = "Seed demo data"

    @transaction.atomic
    def handle(self, *args, **opts):
        for code, name, desc in R.ROLE_CATALOGUE:
            Role.objects.update_or_create(code=code, defaults={"name": name, "description": desc})
        InstitutionProfile.get()
        if User.objects.filter(email="admin@uos.test").exists():
            self._seed_verification_if_empty()
            self.stdout.write("Demo data already present. Roles refreshed.")
            return
        today = timezone.localdate()

        def user(email, first, last, role=None, scope=("global", None)):
            u = User.objects.create_user(email=email, password=PASSWORD, first_name=first, last_name=last)
            if role:
                UserRole.objects.create(user=u, role=Role.objects.get(code=role), scope_type=scope[0], scope_id=scope[1])
            return u

        # structure
        eng = Faculty.objects.create(name="Engineering & Technology", code="ENG")
        bus = Faculty.objects.create(name="Business & Management", code="BUS")
        se = Department.objects.create(faculty=eng, name="Software Engineering", code="SE")
        cs = Department.objects.create(faculty=eng, name="Computer Science", code="CS")
        ba = Department.objects.create(faculty=bus, name="Business Administration", code="BA")
        bse = AcademicProgram.objects.create(department=se, name="Bachelor of Software Engineering", code="BSE", total_credit_requirement=120)
        bcs = AcademicProgram.objects.create(department=cs, name="Bachelor of Computer Science", code="BCS", total_credit_requirement=120)
        bba = AcademicProgram.objects.create(department=ba, name="Bachelor of Business Administration", code="BBA", total_credit_requirement=120)
        year = AcademicYear.objects.create(name=f"{today.year - 1}-{today.year}", start_date=today - timedelta(days=75),
                                           end_date=today + timedelta(days=290), status="active")
        fall = Semester.objects.create(academic_year=year, name="Fall Semester", start_date=today - timedelta(days=60), end_date=today + timedelta(days=90),
                                       registration_start=today - timedelta(days=70), registration_end=today + timedelta(days=30),
                                       grade_deadline=today + timedelta(days=100), status="active")
        spring = Semester.objects.create(academic_year=year, name="Spring Semester", start_date=today + timedelta(days=120), end_date=today + timedelta(days=280),
                                         registration_start=today + timedelta(days=100), registration_end=today + timedelta(days=130), status="planned")

        # staff
        user("superadmin@uos.test", "Sam", "Operator", R.SUPER_ADMIN)
        user("admin@uos.test", "Amina", "Hassan", R.UNI_ADMIN)
        user("registrar@uos.test", "Eleanor", "Vance", R.REGISTRAR)
        dean = user("dean@uos.test", "Daniel", "Okafor", R.DEAN, ("faculty", eng.pk))
        eng.dean = dean
        eng.save()
        hod = user("hod@uos.test", "Hodan", "Warsame", R.HOD, ("department", se.pk))
        se.head = hod
        se.save()
        lect1 = user("lecturer1@uos.test", "Liban", "Farah", R.LECTURER)
        lect2 = user("lecturer2@uos.test", "Maryan", "Ali", R.LECTURER)
        user("admissions@uos.test", "Ahmed", "Nur", R.ADMISSIONS)
        user("affairs@uos.test", "Sagal", "Omar", R.STUDENT_AFFAIRS)
        user("finance@uos.test", "Farah", "Jama", R.FINANCE)

        # courses
        def course(dept, code, title, credits=3, level=100, typ="core"):
            return Course.objects.create(department=dept, code=code, title=title, credit_hours=credits, level=level, course_type=typ,
                                         description=f"{title} - foundations and practice.")
        cs101 = course(cs, "CS101", "Introduction to Programming")
        cs102 = course(cs, "CS102", "Data Structures", level=100)
        mth101 = course(cs, "MTH101", "Calculus I")
        se201 = course(se, "SE201", "Software Engineering Principles", level=200)
        se210 = course(se, "SE210", "Database Systems", level=200)
        bus101 = course(ba, "BUS101", "Principles of Management")
        CoursePrerequisite.objects.create(course=cs102, prerequisite=cs101)
        CoursePrerequisite.objects.create(course=se201, prerequisite=cs101)

        cur = Curriculum.objects.create(program=bse, version="v1", effective_for_cohort=year, status="active")
        for i, (c, sem) in enumerate([(cs101, 1), (mth101, 1), (cs102, 2), (se201, 3), (se210, 3)]):
            CurriculumCourse.objects.create(curriculum=cur, course=c, recommended_semester=sem)
        Curriculum.objects.create(program=bcs, version="v1", effective_for_cohort=year, status="active")

        # offerings, rooms and timetable
        r1 = Room.objects.create(name="A101", building="Block A", capacity=60)
        r2 = Room.objects.create(name="A102", building="Block A", capacity=40)
        lab = Room.objects.create(name="Lab 1", building="Block B", capacity=30)

        def offer(c, lecturer, cap=40):
            return CourseOffering.objects.create(course=c, semester=fall, lecturer=lecturer, class_group="A", capacity=cap, status="open")
        o101 = offer(cs101, lect1, cap=4)
        o102 = offer(cs102, lect1)
        o_m = offer(mth101, lect2)
        o201 = offer(se201, lect2)
        o210 = offer(se210, lect1)
        offer(bus101, None)
        for o, day, st, en, room in [(o101, 0, time(8), time(10), r1), (o101, 2, time(8), time(10), r1), (o102, 1, time(10), time(12), r2),
                                     (o_m, 0, time(10), time(12), r2), (o201, 3, time(9), time(11), r1), (o210, 4, time(9), time(12), lab)]:
            ClassSession.objects.create(offering=o, day_of_week=day, start_time=st, end_time=en, room=room)

        # students
        people = [("amal", "Amal", "Yusuf"), ("bilal", "Bilal", "Hirsi"), ("caasha", "Caasha", "Abdi"), ("deeq", "Deeq", "Mohamud"), ("faduma", "Faduma", "Ismail")]
        students = []
        for n, (key, first, last) in enumerate(people, start=1):
            u = user(f"{key}@uos.test", first, last, R.STUDENT)
            s = Student.objects.create(user=u, student_number=f"{today.year}{n:05d}", program=bse, curriculum=cur, intake=fall,
                                       admission_date=today - timedelta(days=60), enrollment_status="active", phone="+252 61 000 000" + str(n))
            Enrollment.objects.create(student=s, academic_year=year, semester=fall)
            StudentStatusHistory.objects.create(student=s, to_status="active", reason="Seed")
            students.append(s)
        CourseCompletion.objects.create(student=students[0], course=cs101, grade="B", passed=True)  # can take CS102/SE201

        # registrations: fill CS101 to 3/4 seats so capacity is easy to demo
        for s in students[1:4]:
            CourseRegistration.objects.create(student=s, offering=o101, status="registered")
        CourseRegistration.objects.create(student=students[0], offering=o_m, status="registered")
        CourseRegistration.objects.create(student=students[1], offering=o_m, status="registered")

        # attendance history for CS101 (Bilal intentionally low)
        patterns = {students[1]: ["absent", "absent", "present", "late"], students[2]: ["present"] * 4, students[3]: ["present", "excused", "present", "present"]}
        for i in range(4):
            sess = AttendanceSession.objects.create(offering=o101, session_date=today - timedelta(days=21 - i * 5), start_time=time(8), status="closed", created_by=lect1)
            for s, pat in patterns.items():
                AttendanceRecord.objects.create(session=sess, student=s, status=pat[i], recorded_by=lect1)

        # applicants
        def applicant(name, email, program, status, verified=False):
            a = Applicant.objects.create(full_name=name, email=email, phone="+252 61 555 0100", desired_program=program, intake=spring if status != "accepted" else fall,
                                         status=status, submitted_at=timezone.now(), documents_verified=verified, previous_education="Secondary school certificate")
            ApplicationHistory.objects.create(applicant=a, to_status=status, reason="Seed")
            return a
        applicant("Hawa Mire", "hawa@example.test", bse, "submitted")
        applicant("Idil Guled", "idil@example.test", bcs, "under_review")
        applicant("Jama Dahir", "jama@example.test", bba, "info_required")
        applicant("Khadra Salad", "khadra@example.test", bse, "accepted", verified=True)

        # examinations seed data
        from decimal import Decimal
        from apps.examinations.models import Assessment, AssessmentResult, GradeSheet
        from apps.examinations.services import evaluate_grade_sheet, sync_calculated_grades, publish_results, ensure_default_grading_bands
        ensure_default_grading_bands()

        # CS101 Assessments
        a1 = Assessment.objects.create(offering=o101, title="Midterm Examination", assessment_type="midterm", maximum_marks=Decimal("100.00"), weight=Decimal("30.00"))
        a2 = Assessment.objects.create(offering=o101, title="Lab Practicum Quiz", assessment_type="practical", maximum_marks=Decimal("50.00"), weight=Decimal("20.00"))
        a3 = Assessment.objects.create(offering=o101, title="Final Comprehensive Examination", assessment_type="final", maximum_marks=Decimal("100.00"), weight=Decimal("50.00"))

        # Marks for CS101 candidates: students[1], students[2], students[3]
        marks_matrix = {
            students[1]: [Decimal("72.00"), Decimal("40.00"), Decimal("68.00")],
            students[2]: [Decimal("94.00"), Decimal("48.00"), Decimal("91.00")],
            students[3]: [Decimal("85.00"), Decimal("44.00"), Decimal("82.00")],
        }
        for stud, m_list in marks_matrix.items():
            for asm, val in zip([a1, a2, a3], m_list):
                AssessmentResult.objects.create(assessment=asm, student=stud, marks_obtained=val, entered_by=lect1)

        gs101, _ = GradeSheet.objects.get_or_create(offering=o101)
        sync_calculated_grades(o101, lect1)

        # MTH101 assessments and calculation
        m_a1 = Assessment.objects.create(offering=o_m, title="Final Exam", assessment_type="final", maximum_marks=Decimal("100.00"), weight=Decimal("100.00"))
        AssessmentResult.objects.create(assessment=m_a1, student=students[0], marks_obtained=Decimal("92.00"), entered_by=lect2)
        AssessmentResult.objects.create(assessment=m_a1, student=students[1], marks_obtained=Decimal("84.00"), entered_by=lect2)
        gs_m, _ = GradeSheet.objects.get_or_create(offering=o_m)
        sync_calculated_grades(o_m, lect2)

        # finance seed data
        from apps.finance.models import FeeCategory, FeeStructure, Invoice, Payment
        from apps.finance.services import ensure_default_fee_categories, generate_student_invoice, record_payment, toggle_financial_hold
        ensure_default_fee_categories()

        fin_officer = User.objects.get(email="finance@uos.test")

        # Create fee structures for the year
        tuition_cat = FeeCategory.objects.get(code="TUITION")
        FeeStructure.objects.create(name="Undergraduate Tuition Rate", category=tuition_cat, academic_year=year, amount=Decimal("160.00"))

        # Generate invoices and payments for demo students
        inv_amal = generate_student_invoice(students[0], fall, user=fin_officer)
        record_payment(students[0], inv_amal.total_amount, Payment.Method.ACH, ref="ACH-994201", invoice=inv_amal, user=fin_officer)

        inv_bilal = generate_student_invoice(students[1], fall, user=fin_officer)
        record_payment(students[1], Decimal("1000.00"), Payment.Method.CARD, ref="STRIPE-CHG-1029", invoice=inv_bilal, user=fin_officer)
        # Place hold on Bilal for overdue balance
        inv_bilal.due_date = today - timedelta(days=5)
        inv_bilal.status = Invoice.Status.OVERDUE
        inv_bilal.save()
        toggle_financial_hold(students[1], active=True, reason="Delinquent Fall tuition balance exceeding grace threshold.", amount_owed=inv_bilal.balance_due, user=fin_officer)

        inv_caasha = generate_student_invoice(students[2], fall, user=fin_officer)
        record_payment(students[2], inv_caasha.total_amount, Payment.Method.CARD, ref="VISA-4019", invoice=inv_caasha, user=fin_officer)

        inv_deeq = generate_student_invoice(students[3], fall, user=fin_officer)
        record_payment(students[3], Decimal("1500.00"), Payment.Method.WIRE, ref="WIRE-INTL-882", invoice=inv_deeq, user=fin_officer)

        # Student Affairs seed cases
        from apps.affairs.models import AffairsCase, CaseNote
        from apps.affairs.services import add_case_note, create_case, update_case_status
        affairs_officer = User.objects.get(email="affairs@uos.test")

        # Case 1: Hardship Micro-grant for Bilal
        c1 = create_case(
            student=students[1],
            category=AffairsCase.Category.WELFARE,
            priority=AffairsCase.Priority.P2,
            subject="Emergency Textbook & Essential Courseware Grant",
            description="Student experienced temporary family income disruption and lacks required compiler courseware and lab manuals.",
            requested_relief="Micro-grant relief of $450.00 for academic materials.",
            user=affairs_officer,
        )
        update_case_status(
            case=c1,
            status=AffairsCase.Status.RESOLVED,
            user=affairs_officer,
            grant_amount=Decimal("450.00"),
            summary="Emergency grant approved from Student Hardship Fund. Direct bookstore voucher issued.",
        )
        add_case_note(c1, "Financial documentation verified. Bursar notified.", CaseNote.NoteType.INTERNAL, affairs_officer)

        # Case 2: Academic Grievance for Caasha
        c2 = create_case(
            student=students[2],
            category=AffairsCase.Category.ACADEMIC,
            priority=AffairsCase.Priority.P3,
            subject="SWE101 Project Rubric Reassessment Petition",
            description="Student petitions review of Module 2 design document rubric calculation due to missing automated submission timestamp.",
            requested_relief="Faculty dean review of git commit timeline.",
            user=students[2].user,
        )
        update_case_status(
            case=c2,
            status=AffairsCase.Status.UNDER_REVIEW,
            user=affairs_officer,
            assigned_to=affairs_officer,
        )
        add_case_note(c2, "Contacted Department Chair and Course Coordinator for raw git commit log.", CaseNote.NoteType.INTERNAL, affairs_officer)

        # Case 3: Conduct Docket for Deeq
        c3 = create_case(
            student=students[3],
            category=AffairsCase.Category.CONDUCT,
            priority=AffairsCase.Priority.P1,
            subject="Unauthorized Server Room Access Incident",
            description="Campus security reported student entry into Engineering Hall network telecom closet without prior authorization.",
            requested_relief="Disciplinary committee investigation.",
            user=affairs_officer,
        )
        update_case_status(
            case=c3,
            status=AffairsCase.Status.HEARING,
            user=affairs_officer,
            hearing_date=timezone.now() + timedelta(days=3),
            hearing_location="Student Conduct Hearing Chamber (Room 402)",
            assigned_to=affairs_officer,
        )
        add_case_note(c3, "Security footage submitted to Conduct Board panel members.", CaseNote.NoteType.HEARING_SUMMARY, affairs_officer)

        self._seed_verification_if_empty()

        self.stdout.write(self.style.SUCCESS(f"Demo data created. Password for all demo accounts: {PASSWORD}"))
        self.stdout.write("Accounts: superadmin, admin, registrar, dean, hod, lecturer1, lecturer2, admissions, affairs, finance, amal, bilal, caasha, deeq, faduma (@uos.test)")

    def _seed_verification_if_empty(self):
        from apps.verification.models import IssuedCredential, VerificationEvent
        from apps.verification.services import issue_credential, verify_credential

        if IssuedCredential.objects.exists():
            return

        reg_user = User.objects.filter(email="registrar@uos.test").first()
        amal = Student.objects.filter(user__email="amal@uos.test").first()
        caasha = Student.objects.filter(user__email="caasha@uos.test").first()
        deeq = Student.objects.filter(user__email="deeq@uos.test").first()
        faduma = Student.objects.filter(user__email="faduma@uos.test").first()
        if not (reg_user and amal and caasha and deeq and faduma):
            return

        # Older transcript superseded by a fresh issuance for Amal
        old_amal_tr = issue_credential(
            student=amal,
            credential_type=IssuedCredential.CredentialType.TRANSCRIPT,
            issued_by=reg_user,
            recipient_name="MIT EECS Admissions",
        )
        amal_tr = issue_credential(
            student=amal,
            credential_type=IssuedCredential.CredentialType.TRANSCRIPT,
            issued_by=reg_user,
            recipient_name="Stanford Univ. Grad Admissions (#REQ-STAN-2026)",
        )
        caasha_ev = issue_credential(
            student=caasha,
            credential_type=IssuedCredential.CredentialType.ENROLLMENT,
            issued_by=reg_user,
            recipient_name="World Education Services (WES)",
        )
        faduma_dl = issue_credential(
            student=faduma,
            credential_type=IssuedCredential.CredentialType.DEAN_LETTER,
            issued_by=reg_user,
            recipient_name="Oxford Admissions Office",
        )
        deeq_tr = issue_credential(
            student=deeq,
            credential_type=IssuedCredential.CredentialType.TRANSCRIPT,
            issued_by=reg_user,
            recipient_name="Global Talent Verification",
        )

        # Record realistic FERPA verification audit trail events across categories
        verify_credential(
            amal_tr.serial_number,
            requester_name="Stanford Univ. Admissions",
            requester_detail="Graduate Engineering Portal",
            requester_category=VerificationEvent.RequesterCategory.GRADUATE_PORTAL,
            method=VerificationEvent.Method.API_GATEWAY,
            ip_address="10.142.8.21",
        )
        verify_credential(
            caasha_ev.serial_number,
            requester_name="World Education Services",
            requester_detail="WES Credential Evaluator",
            requester_category=VerificationEvent.RequesterCategory.FOREIGN_EVALUATOR,
            method=VerificationEvent.Method.PUBLIC_REGISTRY,
            ip_address="192.88.99.14",
        )
        verify_credential(
            f"{deeq_tr.serial_number}-SHA256:0x00000000000000000000000000000000deadbeef",
            requester_name="Global Tech Recruiting",
            requester_detail="Talent Verification Team",
            requester_category=VerificationEvent.RequesterCategory.EMPLOYER,
            method=VerificationEvent.Method.QR_SCAN,
            ip_address="198.51.100.4",
        )
        verify_credential(
            old_amal_tr.serial_number,
            requester_name="MIT EECS Admissions",
            requester_detail="Doctoral Committee Review",
            requester_category=VerificationEvent.RequesterCategory.GRADUATE_PORTAL,
            method=VerificationEvent.Method.API_GATEWAY,
            ip_address="140.211.9.87",
        )
        verify_credential(
            faduma_dl.serial_number,
            requester_name="Oxford Admissions Office",
            requester_detail="Scholarship Registry",
            requester_category=VerificationEvent.RequesterCategory.FOREIGN_EVALUATOR,
            method=VerificationEvent.Method.PUBLIC_REGISTRY,
            ip_address="198.18.0.55",
        )
