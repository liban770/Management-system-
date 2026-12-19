import crypto from 'node:crypto';

export const ROLES = {
  SUPER_ADMIN: 'SUPER_ADMIN',
  UNI_ADMIN: 'UNI_ADMIN',
  REGISTRAR: 'REGISTRAR',
  DEAN: 'DEAN',
  HOD: 'HOD',
  LECTURER: 'LECTURER',
  STUDENT_AFFAIRS: 'STUDENT_AFFAIRS',
  FINANCE: 'FINANCE',
  ADMISSIONS: 'ADMISSIONS',
  LIBRARIAN: 'LIBRARIAN',
  STUDENT: 'STUDENT',
  PARENT: 'PARENT',
};

export const ROLE_CATALOGUE = [
  { code: ROLES.SUPER_ADMIN, name: 'Super Administrator', description: 'Technical operation: settings, security, accounts, audit. No grade or financial record authority.' },
  { code: ROLES.UNI_ADMIN, name: 'University Administrator', description: 'Institution structure, academic calendar, staff accounts, workflows.' },
  { code: ROLES.REGISTRAR, name: 'Registrar', description: 'Official student records, enrollment, registration approval.' },
  { code: ROLES.DEAN, name: 'Dean', description: 'Faculty-level dashboards and academic oversight within scope.' },
  { code: ROLES.HOD, name: 'Head of Department', description: 'Department courses, registrations, attendance and approvals.' },
  { code: ROLES.LECTURER, name: 'Lecturer', description: 'Assigned courses, attendance and marks.' },
  { code: ROLES.STUDENT_AFFAIRS, name: 'Student Affairs Officer', description: 'Student services, welfare grants, excuses and conduct.' },
  { code: ROLES.FINANCE, name: 'Finance Officer', description: 'Invoices and payments (no academic authority).' },
  { code: ROLES.ADMISSIONS, name: 'Admissions Officer', description: 'Applications, documents and admission decisions.' },
  { code: ROLES.LIBRARIAN, name: 'Librarian', description: 'Library resources (optional module).' },
  { code: ROLES.STUDENT, name: 'Student', description: 'Own profile, registration, timetable and attendance.' },
  { code: ROLES.PARENT, name: 'Parent or Sponsor', description: 'Authorized, student-consented read access.' },
];

export const DEMO_PASSWORD = 'Passw0rd!Uos1';

export const APPLICANT_STATUSES = [
  { value: 'submitted', label: 'Submitted' },
  { value: 'under_review', label: 'Under Review' },
  { value: 'info_required', label: 'Info Required' },
  { value: 'eligible', label: 'Eligible' },
  { value: 'accepted', label: 'Accepted' },
  { value: 'rejected', label: 'Rejected' },
  { value: 'enrolled', label: 'Enrolled' },
];

export const APPLICANT_TRANSITIONS = {
  submitted: ['under_review', 'info_required', 'rejected'],
  under_review: ['info_required', 'eligible', 'rejected'],
  info_required: ['under_review', 'rejected'],
  eligible: ['accepted', 'rejected'],
  accepted: ['rejected'],
  rejected: [],
  enrolled: [],
};

export const STUDENT_STATUSES = [
  { value: 'enrolled', label: 'Enrolled' },
  { value: 'active', label: 'Active' },
  { value: 'on_leave', label: 'On Leave' },
  { value: 'suspended', label: 'Suspended' },
  { value: 'withdrawn', label: 'Withdrawn' },
  { value: 'graduated', label: 'Graduated' },
];

export const GRADE_BANDS = [
  { min: 90, letter: 'A', points: 4.0, label: 'Distinction' },
  { min: 85, letter: 'B+', points: 3.5, label: 'Very Good' },
  { min: 80, letter: 'B', points: 3.0, label: 'Good' },
  { min: 75, letter: 'C+', points: 2.5, label: 'Above Average' },
  { min: 70, letter: 'C', points: 2.0, label: 'Satisfactory' },
  { min: 60, letter: 'D', points: 1.0, label: 'Pass' },
  { min: 0, letter: 'F', points: 0.0, label: 'Fail' },
];

export const WEEKDAYS = [
  { idx: 0, short: 'MON', full: 'Monday' },
  { idx: 1, short: 'TUE', full: 'Tuesday' },
  { idx: 2, short: 'WED', full: 'Wednesday' },
  { idx: 3, short: 'THU', full: 'Thursday' },
  { idx: 4, short: 'FRI', full: 'Friday' },
];

function createSeq(start = 1) {
  let n = start;
  return () => n++;
}

export function badgeClass(status) {
  const map = {
    active: 'badge-success',
    enrolled: 'badge-success',
    registered: 'badge-success',
    accepted: 'badge-success',
    verified: 'badge-success',
    published: 'badge-success',
    paid: 'badge-success',
    cleared: 'badge-success',
    resolved: 'badge-success',
    present: 'badge-success',
    graduated: 'badge-info',
    excused: 'badge-info',
    eligible: 'badge-info',
    endorsed: 'badge-info',
    approved: 'badge-info',
    under_review: 'badge-warn',
    info_required: 'badge-warn',
    pending: 'badge-warn',
    submitted: 'badge-warn',
    late: 'badge-warn',
    hearing: 'badge-warn',
    partial: 'badge-warn',
    superseded: 'badge-warn',
    on_leave: 'badge-warn',
    rejected: 'badge-danger',
    suspended: 'badge-danger',
    withdrawn: 'badge-danger',
    absent: 'badge-danger',
    overdue: 'badge-danger',
    revoked: 'badge-danger',
    tampered: 'badge-danger',
    dropped: 'badge-muted',
    closed: 'badge-muted',
    draft: 'badge-muted',
    planned: 'badge-muted',
  };
  return map[String(status || '').toLowerCase()] || 'badge-muted';
}

export function formatLabel(val) {
  return String(val || '')
    .replace(/_/g, ' ')
    .replace(/\b\w/g, (c) => c.toUpperCase());
}

export function scoreToBand(score) {
  const s = Number(score);
  for (const b of GRADE_BANDS) {
    if (s >= b.min) return b;
  }
  return GRADE_BANDS[GRADE_BANDS.length - 1];
}

function isoDateOffset(days) {
  const d = new Date();
  d.setDate(d.getDate() + days);
  return d.toISOString().slice(0, 10);
}

function sha256(str) {
  return crypto.createHash('sha256').update(str).digest('hex');
}

function buildStore() {
  const nextId = createSeq(1);
  const yearNow = new Date().getFullYear();

  const institution = {
    name: 'UniversityOS State University',
    short_name: 'UniversityOS',
    code: 'UOS',
    email: 'registrar@uos.test',
    max_credit_load: 18,
    min_attendance_pct: 75,
    late_policy: 'attended', // 'attended' | 'absent'
    registration_approval: 'auto', // 'auto' | 'registrar'
    block_registration_on_hold: true,
  };

  const faculties = [
    { id: 1, name: 'Engineering & Technology', code: 'ENG', deanId: null },
    { id: 2, name: 'Business & Management', code: 'BUS', deanId: null },
  ];

  const departments = [
    { id: 1, facultyId: 1, name: 'Software Engineering', code: 'SE', headId: null },
    { id: 2, facultyId: 1, name: 'Computer Science', code: 'CS', headId: null },
    { id: 3, facultyId: 2, name: 'Business Administration', code: 'BA', headId: null },
  ];

  const programs = [
    { id: 1, departmentId: 1, name: 'Bachelor of Software Engineering', code: 'BSE', total_credit_requirement: 120 },
    { id: 2, departmentId: 2, name: 'Bachelor of Computer Science', code: 'BCS', total_credit_requirement: 120 },
    { id: 3, departmentId: 3, name: 'Bachelor of Business Administration', code: 'BBA', total_credit_requirement: 120 },
  ];

  const academicYears = [
    { id: 1, name: `${yearNow - 1}-${yearNow}`, start_date: isoDateOffset(-75), end_date: isoDateOffset(290), status: 'active' },
  ];

  const semesters = [
    {
      id: 1,
      academicYearId: 1,
      name: 'Fall Semester',
      start_date: isoDateOffset(-60),
      end_date: isoDateOffset(90),
      registration_start: isoDateOffset(-70),
      registration_end: isoDateOffset(30),
      grade_deadline: isoDateOffset(100),
      status: 'active',
    },
    {
      id: 2,
      academicYearId: 1,
      name: 'Spring Semester',
      start_date: isoDateOffset(120),
      end_date: isoDateOffset(280),
      registration_start: isoDateOffset(100),
      registration_end: isoDateOffset(130),
      grade_deadline: isoDateOffset(290),
      status: 'planned',
    },
  ];

  const users = [];
  function addUser(email, first_name, last_name, roleCode, scope_type = 'global', scope_id = null) {
    const roleMeta = ROLE_CATALOGUE.find((r) => r.code === roleCode);
    const u = {
      id: nextId(),
      email,
      password: DEMO_PASSWORD,
      first_name,
      last_name,
      is_active: true,
      roles: [{ code: roleCode, name: roleMeta?.name || roleCode, scope_type, scope_id }],
      get full_name() {
        return `${this.first_name} ${this.last_name}`.trim();
      },
      get initials() {
        return `${this.first_name[0] || ''}${this.last_name[0] || ''}`.toUpperCase();
      },
      get primary_role_name() {
        return this.roles[0]?.name || 'User';
      },
    };
    users.push(u);
    return u;
  }

  addUser('superadmin@uos.test', 'Sam', 'Operator', ROLES.SUPER_ADMIN);
  addUser('admin@uos.test', 'Amina', 'Hassan', ROLES.UNI_ADMIN);
  const registrarUser = addUser('registrar@uos.test', 'Eleanor', 'Vance', ROLES.REGISTRAR);
  const deanUser = addUser('dean@uos.test', 'Daniel', 'Okafor', ROLES.DEAN, 'faculty', 1);
  faculties[0].deanId = deanUser.id;
  const hodUser = addUser('hod@uos.test', 'Hodan', 'Warsame', ROLES.HOD, 'department', 1);
  departments[0].headId = hodUser.id;
  const lect1 = addUser('lecturer1@uos.test', 'Liban', 'Farah', ROLES.LECTURER);
  const lect2 = addUser('lecturer2@uos.test', 'Maryan', 'Ali', ROLES.LECTURER);
  addUser('admissions@uos.test', 'Ahmed', 'Nur', ROLES.ADMISSIONS);
  const affairsUser = addUser('affairs@uos.test', 'Sagal', 'Omar', ROLES.STUDENT_AFFAIRS);
  const finUser = addUser('finance@uos.test', 'Farah', 'Jama', ROLES.FINANCE);

  const courses = [
    { id: 1, departmentId: 2, code: 'CS101', title: 'Introduction to Programming', credit_hours: 3, level: 100, course_type: 'core', prerequisites: [] },
    { id: 2, departmentId: 2, code: 'CS102', title: 'Data Structures', credit_hours: 3, level: 100, course_type: 'core', prerequisites: [1] },
    { id: 3, departmentId: 2, code: 'MTH101', title: 'Calculus I', credit_hours: 3, level: 100, course_type: 'core', prerequisites: [] },
    { id: 4, departmentId: 1, code: 'SE201', title: 'Software Engineering Principles', credit_hours: 3, level: 200, course_type: 'core', prerequisites: [1] },
    { id: 5, departmentId: 1, code: 'SE210', title: 'Database Systems', credit_hours: 3, level: 200, course_type: 'core', prerequisites: [] },
    { id: 6, departmentId: 3, code: 'BUS101', title: 'Principles of Management', credit_hours: 3, level: 100, course_type: 'core', prerequisites: [] },
  ];

  const rooms = [
    { id: 1, name: 'A101', building: 'Block A', capacity: 60 },
    { id: 2, name: 'A102', building: 'Block A', capacity: 40 },
    { id: 3, name: 'Lab 1', building: 'Block B', capacity: 30 },
  ];

  const offerings = [
    { id: 1, courseId: 1, semesterId: 1, lecturerId: lect1.id, class_group: 'A', capacity: 4, status: 'open' },
    { id: 2, courseId: 2, semesterId: 1, lecturerId: lect1.id, class_group: 'A', capacity: 40, status: 'open' },
    { id: 3, courseId: 3, semesterId: 1, lecturerId: lect2.id, class_group: 'A', capacity: 40, status: 'open' },
    { id: 4, courseId: 4, semesterId: 1, lecturerId: lect2.id, class_group: 'A', capacity: 40, status: 'open' },
    { id: 5, courseId: 5, semesterId: 1, lecturerId: lect1.id, class_group: 'A', capacity: 40, status: 'open' },
    { id: 6, courseId: 6, semesterId: 1, lecturerId: null, class_group: 'A', capacity: 40, status: 'open' },
  ];

  const classSessions = [
    { id: 1, offeringId: 1, day_of_week: 0, start_time: '08:00', end_time: '10:00', roomId: 1 },
    { id: 2, offeringId: 1, day_of_week: 2, start_time: '08:00', end_time: '10:00', roomId: 1 },
    { id: 3, offeringId: 2, day_of_week: 1, start_time: '10:00', end_time: '12:00', roomId: 2 },
    { id: 4, offeringId: 3, day_of_week: 0, start_time: '10:00', end_time: '12:00', roomId: 2 },
    { id: 5, offeringId: 4, day_of_week: 3, start_time: '09:00', end_time: '11:00', roomId: 1 },
    { id: 6, offeringId: 5, day_of_week: 4, start_time: '09:00', end_time: '12:00', roomId: 3 },
  ];

  const people = [
    ['amal', 'Amal', 'Yusuf'],
    ['bilal', 'Bilal', 'Hirsi'],
    ['caasha', 'Caasha', 'Abdi'],
    ['deeq', 'Deeq', 'Mohamud'],
    ['faduma', 'Faduma', 'Ismail'],
  ];

  const students = people.map(([key, first, last], idx) => {
    const u = addUser(`${key}@uos.test`, first, last, ROLES.STUDENT);
    return {
      id: idx + 1,
      userId: u.id,
      student_number: `${yearNow}${String(idx + 1).padStart(5, '0')}`,
      programId: 1,
      intakeId: 1,
      admission_date: isoDateOffset(-60),
      enrollment_status: 'active',
      current_academic_level: 100,
      phone: `+252 61 000 000${idx + 1}`,
      financial_hold: key === 'bilal',
      financial_hold_reason: key === 'bilal' ? 'Delinquent Fall tuition balance exceeding grace threshold.' : '',
      completedCourses: key === 'amal' ? [{ courseId: 1, grade: 'B', points: 3.0, passed: true }] : [],
      statusHistory: [{ to_status: 'active', reason: 'Seed', at: isoDateOffset(-60) }],
    };
  });

  const registrations = [
    { id: nextId(), studentId: 2, offeringId: 1, status: 'registered', created_at: isoDateOffset(-55) },
    { id: nextId(), studentId: 3, offeringId: 1, status: 'registered', created_at: isoDateOffset(-55) },
    { id: nextId(), studentId: 4, offeringId: 1, status: 'registered', created_at: isoDateOffset(-55) },
    { id: nextId(), studentId: 1, offeringId: 3, status: 'registered', created_at: isoDateOffset(-55) },
    { id: nextId(), studentId: 2, offeringId: 3, status: 'registered', created_at: isoDateOffset(-55) },
  ];

  const attendanceSessions = [];
  const attendanceRecords = [];
  const patterns = {
    2: ['absent', 'absent', 'present', 'late'],
    3: ['present', 'present', 'present', 'present'],
    4: ['present', 'excused', 'present', 'present'],
  };
  for (let i = 0; i < 4; i++) {
    const sid = nextId();
    attendanceSessions.push({
      id: sid,
      offeringId: 1,
      session_date: isoDateOffset(-(21 - i * 5)),
      start_time: '08:00',
      status: 'closed',
      createdById: lect1.id,
    });
    for (const [stuIdStr, pat] of Object.entries(patterns)) {
      attendanceRecords.push({
        id: nextId(),
        sessionId: sid,
        studentId: Number(stuIdStr),
        status: pat[i],
        recordedById: lect1.id,
        corrections: [],
      });
    }
  }

  const applicants = [
    {
      id: 1,
      application_number: `APP-${yearNow}-0001`,
      full_name: 'Hawa Mire',
      email: 'hawa@example.test',
      phone: '+252 61 555 0100',
      desiredProgramId: 1,
      intakeId: 2,
      status: 'submitted',
      documents_verified: false,
      previous_education: 'Secondary school certificate',
      submitted_at: isoDateOffset(-5),
      history: [{ to_status: 'submitted', reason: 'Seed', at: isoDateOffset(-5), by: 'system' }],
    },
    {
      id: 2,
      application_number: `APP-${yearNow}-0002`,
      full_name: 'Idil Guled',
      email: 'idil@example.test',
      phone: '+252 61 555 0101',
      desiredProgramId: 2,
      intakeId: 2,
      status: 'under_review',
      documents_verified: false,
      previous_education: 'Secondary school certificate',
      submitted_at: isoDateOffset(-8),
      history: [{ to_status: 'under_review', reason: 'Seed', at: isoDateOffset(-8), by: 'admissions@uos.test' }],
    },
    {
      id: 3,
      application_number: `APP-${yearNow}-0003`,
      full_name: 'Jama Dahir',
      email: 'jama@example.test',
      phone: '+252 61 555 0102',
      desiredProgramId: 3,
      intakeId: 2,
      status: 'info_required',
      documents_verified: false,
      previous_education: 'Secondary school certificate',
      submitted_at: isoDateOffset(-10),
      history: [{ to_status: 'info_required', reason: 'Awaiting certified transcript', at: isoDateOffset(-10), by: 'admissions@uos.test' }],
    },
    {
      id: 4,
      application_number: `APP-${yearNow}-0004`,
      full_name: 'Khadra Salad',
      email: 'khadra@example.test',
      phone: '+252 61 555 0103',
      desiredProgramId: 1,
      intakeId: 1,
      status: 'accepted',
      documents_verified: true,
      previous_education: 'Secondary school certificate',
      submitted_at: isoDateOffset(-14),
      history: [{ to_status: 'accepted', reason: 'Meets all academic criteria', at: isoDateOffset(-12), by: 'admissions@uos.test' }],
    },
  ];

  const gradeSheets = [
    {
      id: 1,
      offeringId: 1,
      status: 'draft', // draft -> submitted -> endorsed -> approved -> published
      grades: [
        { studentId: 2, midterm: 72, practical: 40, finalExam: 68, total_score: 71.6, letter_grade: 'C', points: 2.0, is_published: false },
        { studentId: 3, midterm: 94, practical: 48, finalExam: 91, total_score: 92.9, letter_grade: 'A', points: 4.0, is_published: false },
        { studentId: 4, midterm: 85, practical: 44, finalExam: 82, total_score: 84.1, letter_grade: 'B', points: 3.0, is_published: false },
      ],
    },
    {
      id: 2,
      offeringId: 3,
      status: 'published',
      grades: [
        { studentId: 1, midterm: 90, practical: 46, finalExam: 92, total_score: 92.0, letter_grade: 'A', points: 4.0, is_published: true },
        { studentId: 2, midterm: 82, practical: 42, finalExam: 84, total_score: 84.0, letter_grade: 'B', points: 3.0, is_published: true },
      ],
    },
  ];

  const gradeAmendments = [];

  const invoices = [
    { id: 1, invoice_number: `INV-${yearNow}-1001`, studentId: 1, semesterId: 1, total_amount: 1920.0, amount_paid: 1920.0, status: 'paid', due_date: isoDateOffset(20) },
    { id: 2, invoice_number: `INV-${yearNow}-1002`, studentId: 2, semesterId: 1, total_amount: 1920.0, amount_paid: 1000.0, status: 'overdue', due_date: isoDateOffset(-5) },
    { id: 3, invoice_number: `INV-${yearNow}-1003`, studentId: 3, semesterId: 1, total_amount: 1920.0, amount_paid: 1920.0, status: 'paid', due_date: isoDateOffset(20) },
    { id: 4, invoice_number: `INV-${yearNow}-1004`, studentId: 4, semesterId: 1, total_amount: 1920.0, amount_paid: 1500.0, status: 'partial', due_date: isoDateOffset(15) },
  ];

  const payments = [
    { id: 1, studentId: 1, invoiceId: 1, amount: 1920.0, method: 'ACH', reference: 'ACH-994201', status: 'cleared', paid_at: isoDateOffset(-30), recordedById: finUser.id },
    { id: 2, studentId: 2, invoiceId: 2, amount: 1000.0, method: 'CARD', reference: 'STRIPE-CHG-1029', status: 'cleared', paid_at: isoDateOffset(-25), recordedById: finUser.id },
    { id: 3, studentId: 3, invoiceId: 3, amount: 1920.0, method: 'CARD', reference: 'VISA-4019', status: 'cleared', paid_at: isoDateOffset(-20), recordedById: finUser.id },
    { id: 4, studentId: 4, invoiceId: 4, amount: 1500.0, method: 'WIRE', reference: 'WIRE-INTL-882', status: 'cleared', paid_at: isoDateOffset(-10), recordedById: finUser.id },
  ];

  const affairsCases = [
    {
      id: 1,
      case_number: `CAS-${yearNow}-001`,
      studentId: 2,
      category: 'welfare',
      priority: 'P2',
      subject: 'Emergency Textbook & Essential Courseware Grant',
      description: 'Student experienced temporary family income disruption and lacks required compiler courseware and lab manuals.',
      requested_relief: 'Micro-grant relief of $450.00 for academic materials.',
      status: 'resolved',
      grant_amount_approved: 450.0,
      assignedToId: affairsUser.id,
      created_at: isoDateOffset(-18),
      resolved_at: isoDateOffset(-14),
      notes: [
        { type: 'decision', text: 'Emergency grant approved from Student Hardship Fund. Direct bookstore voucher issued.', by: affairsUser.email, at: isoDateOffset(-14) },
        { type: 'internal', text: 'Financial documentation verified. Bursar notified.', by: affairsUser.email, at: isoDateOffset(-14) },
      ],
    },
    {
      id: 2,
      case_number: `CAS-${yearNow}-002`,
      studentId: 3,
      category: 'academic',
      priority: 'P3',
      subject: 'SWE101 Project Rubric Reassessment Petition',
      description: 'Student petitions review of Module 2 design document rubric calculation due to missing automated submission timestamp.',
      requested_relief: 'Faculty dean review of git commit timeline.',
      status: 'under_review',
      grant_amount_approved: 0,
      assignedToId: affairsUser.id,
      created_at: isoDateOffset(-7),
      resolved_at: null,
      notes: [
        { type: 'internal', text: 'Contacted Department Chair and Course Coordinator for raw git commit log.', by: affairsUser.email, at: isoDateOffset(-6) },
      ],
    },
    {
      id: 3,
      case_number: `CAS-${yearNow}-003`,
      studentId: 4,
      category: 'conduct',
      priority: 'P1',
      subject: 'Unauthorized Server Room Access Incident',
      description: 'Campus security reported student entry into Engineering Hall network telecom closet without prior authorization.',
      requested_relief: 'Disciplinary committee investigation.',
      status: 'hearing',
      grant_amount_approved: 0,
      assignedToId: affairsUser.id,
      hearing_date: isoDateOffset(3),
      hearing_location: 'Student Conduct Hearing Chamber (Room 402)',
      created_at: isoDateOffset(-3),
      resolved_at: null,
      notes: [
        { type: 'hearing_summary', text: 'Security footage submitted to Conduct Board panel members.', by: affairsUser.email, at: isoDateOffset(-2) },
      ],
    },
  ];

  let ledgerBlock = 1042;
  const credentials = [];
  const verificationEvents = [];

  function issueCredential(studentId, credential_type, issuedById, recipient_name) {
    const stu = students.find((s) => s.id === studentId);
    const id = nextId();
    const serial_number = `UOS-${yearNow}-${String(id).padStart(5, '0')}`;
    const issued_at = new Date().toISOString();
    const block_number = ++ledgerBlock;
    const gpa = computeStudentGpa(studentId);
    const payload_snapshot = { cgpa: gpa.cgpa, standing: gpa.standing, student_number: stu.student_number };
    const document_hash = sha256(`${serial_number}|${stu.student_number}|${credential_type}|${issued_at}|${block_number}`);

    // Supersede previous verified credential of the same type for this student
    for (const existing of credentials) {
      if (existing.studentId === studentId && existing.credential_type === credential_type && existing.status === 'verified') {
        existing.status = 'superseded';
        existing.supersededById = id;
      }
    }

    const cred = {
      id,
      serial_number,
      studentId,
      credential_type,
      recipient_name: recipient_name || 'Official Recipient',
      issuedById,
      issued_at,
      block_number,
      document_hash,
      status: 'verified',
      revocation_reason: '',
      supersededById: null,
      payload_snapshot,
    };
    credentials.unshift(cred);
    return cred;
  }

  function verifyCredential(rawQuery, requester_name = 'Public Verifier', requester_category = 'employer', method = 'public_registry') {
    const query = String(rawQuery || '').trim();
    const parts = query.split('-SHA256:');
    const serialPart = parts[0].trim();
    const suppliedHash = parts[1] ? parts[1].replace(/^0x/i, '').toLowerCase() : null;

    const cred = credentials.find(
      (c) => c.serial_number.toLowerCase() === serialPart.toLowerCase() || c.document_hash.toLowerCase() === query.replace(/^0x/i, '').toLowerCase()
    );

    let status = 'not_found';
    let is_authentic = false;
    let tamper_detected = false;

    if (cred) {
      if (suppliedHash && suppliedHash !== cred.document_hash.toLowerCase()) {
        status = 'tampered';
        tamper_detected = true;
      } else if (cred.status === 'revoked') {
        status = 'revoked';
      } else if (cred.status === 'superseded') {
        status = 'superseded';
      } else {
        status = 'verified';
        is_authentic = true;
      }
    }

    const event = Object.freeze({
      id: nextId(),
      query,
      credentialId: cred ? cred.id : null,
      serial_number: cred ? cred.serial_number : serialPart,
      requester_name: requester_name || 'Anonymous Verifier',
      requester_category,
      method,
      result_status: status,
      verified_at: new Date().toISOString(),
    });
    verificationEvents.unshift(event);

    return { query, cred, status, is_authentic, tamper_detected, event };
  }

  function computeStudentGpa(studentId) {
    const stu = students.find((s) => s.id === studentId);
    let totalPoints = 0;
    let totalCredits = 0;
    if (stu) {
      for (const comp of stu.completedCourses) {
        const course = courses.find((c) => c.id === comp.courseId);
        const cr = course?.credit_hours || 3;
        totalPoints += comp.points * cr;
        totalCredits += cr;
      }
    }
    for (const sheet of gradeSheets) {
      if (sheet.status !== 'published') continue;
      const offering = offerings.find((o) => o.id === sheet.offeringId);
      const course = courses.find((c) => c.id === offering?.courseId);
      const cr = course?.credit_hours || 3;
      const entry = sheet.grades.find((g) => g.studentId === studentId);
      if (entry) {
        totalPoints += entry.points * cr;
        totalCredits += cr;
      }
    }
    const cgpa = totalCredits > 0 ? (totalPoints / totalCredits).toFixed(2) : '0.00';
    const num = Number(cgpa);
    const standing = num >= 3.5 ? "Dean's List" : num >= 2.0 ? 'Good Standing' : totalCredits === 0 ? 'New Standing' : 'Academic Probation';
    return { cgpa, standing, totalCredits };
  }

  function computeAttendanceRate(studentId, offeringId) {
    const sessionIds = new Set(attendanceSessions.filter((s) => s.offeringId === offeringId).map((s) => s.id));
    const recs = attendanceRecords.filter((r) => r.studentId === studentId && sessionIds.has(r.sessionId));
    const countable = recs.filter((r) => r.status !== 'excused');
    if (countable.length === 0) return { rate: null, attended: 0, total: 0, below: false };
    const attended = countable.filter((r) => r.status === 'present' || (r.status === 'late' && institution.late_policy === 'attended')).length;
    const rate = Number(((attended / countable.length) * 100).toFixed(1));
    return { rate, attended, total: countable.length, below: rate < institution.min_attendance_pct };
  }

  function computeStudentBalance(studentId) {
    const stu = students.find((s) => s.id === studentId);
    const stuInvoices = invoices.filter((i) => i.studentId === studentId);
    const cumulative_billed = stuInvoices.reduce((acc, i) => acc + i.total_amount, 0);
    const total_settled = stuInvoices.reduce((acc, i) => acc + i.amount_paid, 0);
    const current_balance = Math.max(0, Number((cumulative_billed - total_settled).toFixed(2)));
    const overdue_amount = stuInvoices
      .filter((i) => i.status === 'overdue')
      .reduce((acc, i) => acc + Math.max(0, i.total_amount - i.amount_paid), 0);
    return {
      cumulative_billed,
      total_settled,
      current_balance,
      overdue_amount,
      has_financial_hold: Boolean(stu?.financial_hold),
      invoices: stuInvoices,
    };
  }

  function getFinanceKpis() {
    const total_billed = invoices.reduce((s, i) => s + i.total_amount, 0);
    const total_collected = invoices.reduce((s, i) => s + i.amount_paid, 0);
    const outstanding_ar = Math.max(0, total_billed - total_collected);
    const active_holds = students.filter((s) => s.financial_hold).length;
    return { total_billed, total_collected, outstanding_ar, active_holds };
  }

  const auditEvents = [];
  function logAudit(action, actorEmail, target, reason = '') {
    auditEvents.unshift(
      Object.freeze({
        id: nextId(),
        action,
        actor_email: actorEmail || 'system',
        target: target || '',
        reason,
        created_at: new Date().toISOString(),
      })
    );
  }

  const notifications = [
    { id: nextId(), userId: students[0].userId, title: 'Fall Semester registration active', body: 'Your course schedule and digital academic ID are ready.', read: false, created_at: isoDateOffset(-2) },
    { id: nextId(), userId: students[1].userId, title: 'Action Required: Financial Hold', body: 'Your Fall tuition invoice is overdue. Please settle your balance to lift registration holds.', read: false, created_at: isoDateOffset(-1) },
    { id: nextId(), userId: registrarUser.id, title: 'Accepted applicant awaiting enrollment', body: 'Khadra Salad (APP-0004) has verified documents and is ready for registrar enrollment.', read: false, created_at: isoDateOffset(-1) },
  ];

  // Seed initial credentials & verification events
  const oldAmalTr = issueCredential(1, 'transcript', registrarUser.id, 'MIT EECS Admissions');
  const amalTr = issueCredential(1, 'transcript', registrarUser.id, 'Stanford Univ. Grad Admissions (#REQ-STAN-2026)');
  const caashaEv = issueCredential(3, 'enrollment', registrarUser.id, 'World Education Services (WES)');
  const fadumaDl = issueCredential(5, 'dean_letter', registrarUser.id, 'Oxford Admissions Office');
  const deeqTr = issueCredential(4, 'transcript', registrarUser.id, 'Global Talent Verification');

  verifyCredential(amalTr.serial_number, 'Stanford Univ. Admissions', 'graduate_portal', 'api_gateway');
  verifyCredential(caashaEv.serial_number, 'World Education Services', 'foreign_evaluator', 'public_registry');
  verifyCredential(`${deeqTr.serial_number}-SHA256:0x0000000000000000deadbeef`, 'Global Tech Recruiting', 'employer', 'qr_scan');
  verifyCredential(oldAmalTr.serial_number, 'MIT EECS Admissions', 'graduate_portal', 'api_gateway');
  verifyCredential(fadumaDl.serial_number, 'Oxford Admissions Office', 'foreign_evaluator', 'public_registry');

  logAudit('system.seed', 'system', 'UniversityOS', 'Demo institutional dataset initialized');
  logAudit('finance.hold', 'finance@uos.test', `Student:${students[1].student_number}`, 'Delinquent Fall tuition balance');
  logAudit('credential.issued', 'registrar@uos.test', amalTr.serial_number, 'Official transcript anchored to ledger');
  logAudit('affairs.resolve', 'affairs@uos.test', 'CAS-001', 'Approved $450.00 emergency hardship grant');

  return {
    nextId,
    institution,
    faculties,
    departments,
    programs,
    academicYears,
    semesters,
    users,
    courses,
    rooms,
    offerings,
    classSessions,
    students,
    registrations,
    attendanceSessions,
    attendanceRecords,
    applicants,
    gradeSheets,
    gradeAmendments,
    invoices,
    payments,
    affairsCases,
    credentials,
    verificationEvents,
    auditEvents,
    notifications,
    getLatestBlock: () => ledgerBlock,
    issueCredential,
    verifyCredential,
    computeStudentGpa,
    computeAttendanceRate,
    computeStudentBalance,
    getFinanceKpis,
    logAudit,
  };
}

export const store = buildStore();
