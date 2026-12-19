import crypto from 'node:crypto';
import express from 'express';
import {
  APPLICANT_STATUSES,
  APPLICANT_TRANSITIONS,
  DEMO_PASSWORD,
  ROLE_CATALOGUE,
  ROLES,
  STUDENT_STATUSES,
  WEEKDAYS,
  scoreToBand,
  store,
} from './store.js';
import {
  clearLoginFailures,
  flash,
  hasRole,
  isLockedOut,
  recordLoginFailure,
  requireAuth,
  requireRoles,
  studentsFor,
} from './auth.js';

export const router = express.Router();

// Helpers to hydrate relational records from in-memory arrays
function hydrateStudent(s) {
  if (!s) return null;
  const user = store.users.find((u) => u.id === s.userId);
  const program = store.programs.find((p) => p.id === s.programId);
  const department = store.departments.find((d) => d.id === program?.departmentId);
  const faculty = store.faculties.find((f) => f.id === department?.facultyId);
  return { ...s, user, program, department, faculty, full_name: user?.full_name || 'Student' };
}

function hydrateOffering(o) {
  if (!o) return null;
  const course = store.courses.find((c) => c.id === o.courseId);
  const semester = store.semesters.find((s) => s.id === o.semesterId);
  const lecturer = store.users.find((u) => u.id === o.lecturerId) || null;
  const regCount = store.registrations.filter((r) => r.offeringId === o.id && ['registered', 'pending'].includes(r.status)).length;
  return { ...o, course, semester, lecturer, regCount };
}

function hydrateSession(cs) {
  const offering = hydrateOffering(store.offerings.find((o) => o.id === cs.offeringId));
  const room = store.rooms.find((r) => r.id === cs.roomId);
  return { ...cs, offering, room };
}

function hydrateApplicant(a) {
  if (!a) return null;
  const program = store.programs.find((p) => p.id === a.desiredProgramId);
  const intake = store.semesters.find((s) => s.id === a.intakeId);
  return {
    ...a,
    program,
    intake,
    allowed_next: APPLICANT_TRANSITIONS[a.status] || [],
  };
}

function hydrateCredential(c) {
  if (!c) return null;
  const student = hydrateStudent(store.students.find((s) => s.id === c.studentId));
  const issuer = store.users.find((u) => u.id === c.issuedById);
  const supersededBy = c.supersededById ? store.credentials.find((x) => x.id === c.supersededById) : null;
  return { ...c, student, issuer, supersededBy };
}

function activeSemester() {
  return store.semesters.find((s) => ['open_registration', 'active'].includes(s.status)) || store.semesters[0];
}

// ============================================================================
// AUTHENTICATION & ACCOUNTS
// ============================================================================
router.get('/accounts/login/', (req, res) => {
  if (req.user) return res.redirect('/');
  return res.render('login', {
    title: 'Sign in',
    error: null,
    email: '',
    nextUrl: req.query.next || '/',
    demoPassword: DEMO_PASSWORD,
  });
});

router.post('/accounts/login/', (req, res) => {
  const email = String(req.body.username || req.body.email || '').trim().toLowerCase();
  const password = String(req.body.password || '');
  const nextUrl = String(req.body.next || '/');

  if (isLockedOut(email)) {
    return res.render('login', {
      title: 'Sign in',
      error: 'Too many failed attempts. Please wait 15 minutes before trying again.',
      email,
      nextUrl,
      demoPassword: DEMO_PASSWORD,
    });
  }

  const user = store.users.find((u) => u.email.toLowerCase() === email && u.is_active);
  if (!user || user.password !== password) {
    recordLoginFailure(email);
    return res.render('login', {
      title: 'Sign in',
      error: 'Invalid email address or password.',
      email,
      nextUrl,
      demoPassword: DEMO_PASSWORD,
    });
  }

  clearLoginFailures(email);
  req.session.userId = user.id;
  store.logAudit('auth.login', user.email, `User:${user.id}`);
  const safeNext = nextUrl.startsWith('/') && !nextUrl.startsWith('//') ? nextUrl : '/';
  return res.redirect(safeNext);
});

router.post('/accounts/logout/', (req, res) => {
  if (req.user) store.logAudit('auth.logout', req.user.email, `User:${req.user.id}`);
  req.session.destroy(() => res.redirect('/accounts/login/'));
});

router.get('/accounts/users/', requireRoles(ROLES.UNI_ADMIN, ROLES.SUPER_ADMIN), (req, res) => {
  return res.render('admin_pages', {
    title: 'Users & Roles',
    crumb: 'Users & Roles',
    mode: 'users',
    users: store.users,
    roles: ROLE_CATALOGUE,
    faculties: store.faculties,
    departments: store.departments,
    programs: store.programs,
    semesters: store.semesters,
    auditEvents: store.auditEvents,
    notifications: [],
  });
});

router.get('/accounts/matrix/', requireRoles(ROLES.UNI_ADMIN, ROLES.SUPER_ADMIN), (req, res) => {
  const modules = [
    { name: 'Admissions Pipeline', roles: [ROLES.ADMISSIONS, ROLES.REGISTRAR, ROLES.UNI_ADMIN] },
    { name: 'Student Registry', roles: [ROLES.REGISTRAR, ROLES.UNI_ADMIN, ROLES.DEAN, ROLES.HOD, ROLES.STUDENT_AFFAIRS, ROLES.LECTURER] },
    { name: 'Course Registration', roles: [ROLES.STUDENT, ROLES.REGISTRAR, ROLES.HOD, ROLES.UNI_ADMIN, ROLES.DEAN] },
    { name: 'Attendance Roster', roles: [ROLES.STUDENT, ROLES.LECTURER, ROLES.HOD, ROLES.DEAN, ROLES.REGISTRAR, ROLES.STUDENT_AFFAIRS, ROLES.UNI_ADMIN] },
    { name: 'Examinations & Grades', roles: [ROLES.LECTURER, ROLES.HOD, ROLES.DEAN, ROLES.REGISTRAR, ROLES.UNI_ADMIN] },
    { name: 'Finance & Invoicing', roles: [ROLES.FINANCE, ROLES.UNI_ADMIN, ROLES.SUPER_ADMIN] },
    { name: 'Student Affairs Dossiers', roles: [ROLES.STUDENT_AFFAIRS, ROLES.UNI_ADMIN, ROLES.DEAN, ROLES.SUPER_ADMIN] },
    { name: 'Credential Verification', roles: [ROLES.STUDENT, ROLES.REGISTRAR, ROLES.UNI_ADMIN, ROLES.SUPER_ADMIN, ROLES.DEAN, ROLES.HOD] },
    { name: 'Audit Logs & RBAC', roles: [ROLES.UNI_ADMIN, ROLES.SUPER_ADMIN] },
  ];
  return res.render('admin_pages', {
    title: 'Permission Matrix',
    crumb: 'Permission Matrix',
    mode: 'matrix',
    roles: ROLE_CATALOGUE,
    modules,
    users: store.users,
    faculties: store.faculties,
    departments: store.departments,
    programs: store.programs,
    semesters: store.semesters,
    auditEvents: store.auditEvents,
    notifications: [],
  });
});

// ============================================================================
// DASHBOARD & MOBILE COMPANION
// ============================================================================
router.get('/', requireAuth, (req, res) => {
  const u = req.user;
  const semester = activeSemester();
  const todayIdx = Math.min(4, Math.max(0, new Date().getDay() - 1));

  const studentProfile = store.students.find((s) => s.userId === u.id);
  if (hasRole(u, ROLES.STUDENT) && studentProfile) {
    const stu = hydrateStudent(studentProfile);
    const regs = store.registrations
      .filter((r) => r.studentId === stu.id && ['registered', 'pending'].includes(r.status))
      .map((r) => ({ ...r, offering: hydrateOffering(store.offerings.find((o) => o.id === r.offeringId)) }));
    const regOfferingIds = new Set(regs.filter((r) => r.status === 'registered').map((r) => r.offeringId));
    const today_sessions = store.classSessions
      .filter((cs) => cs.day_of_week === todayIdx && regOfferingIds.has(cs.offeringId))
      .map(hydrateSession);
    const attendance = regs
      .filter((r) => r.status === 'registered')
      .map((r) => ({ offering: r.offering, ...store.computeAttendanceRate(stu.id, r.offeringId) }));
    const gpa_data = store.computeStudentGpa(stu.id);
    const balance_info = store.computeStudentBalance(stu.id);
    const open_cases = store.affairsCases.filter((c) => c.studentId === stu.id && !['resolved', 'closed'].includes(c.status)).length;
    const credits = regs.reduce((sum, r) => sum + (r.offering?.course?.credit_hours || 0), 0);

    return res.render('dashboard_student', {
      title: 'Dashboard',
      crumb: 'Student Portal',
      semester,
      student: stu,
      regs,
      today_sessions,
      attendance,
      gpa_data,
      balance_info,
      open_cases,
      credits,
    });
  }

  if (hasRole(u, ROLES.LECTURER) && !hasRole(u, ROLES.REGISTRAR, ROLES.UNI_ADMIN, ROLES.DEAN, ROLES.HOD)) {
    const offerings = store.offerings.filter((o) => o.lecturerId === u.id).map(hydrateOffering);
    const offeringIds = new Set(offerings.map((o) => o.id));
    const today_sessions = store.classSessions
      .filter((cs) => cs.day_of_week === todayIdx && offeringIds.has(cs.offeringId))
      .map(hydrateSession);
    const open_sessions = store.attendanceSessions
      .filter((s) => s.status === 'open' && offeringIds.has(s.offeringId))
      .map((s) => ({ ...s, offering: hydrateOffering(store.offerings.find((o) => o.id === s.offeringId)) }));
    const grade_sheets = store.gradeSheets
      .filter((gs) => offeringIds.has(gs.offeringId))
      .map((gs) => ({ ...gs, offering: hydrateOffering(store.offerings.find((o) => o.id === gs.offeringId)) }));

    return res.render('dashboard_lecturer', {
      title: 'Dashboard',
      crumb: 'Lecturer Portal',
      semester,
      todayLabel: new Date().toLocaleDateString('en-US', { weekday: 'long', day: '2-digit', month: 'long', year: 'numeric' }),
      offerings,
      today_sessions,
      open_sessions,
      grade_sheets,
    });
  }

  // Staff / Executive Dashboard
  const byFaculty = store.faculties.map((f) => {
    const deptIds = store.departments.filter((d) => d.facultyId === f.id).map((d) => d.id);
    const progIds = store.programs.filter((p) => deptIds.includes(p.departmentId)).map((p) => p.id);
    return { code: f.code, count: store.students.filter((s) => progIds.includes(s.programId)).length };
  });
  const statusMap = {};
  for (const s of store.students) {
    statusMap[s.enrollment_status] = (statusMap[s.enrollment_status] || 0) + 1;
  }

  return res.render('dashboard_staff', {
    title: 'Dashboard',
    crumb: 'Overview',
    semester,
    active_students: store.students.filter((s) => ['enrolled', 'active'].includes(s.enrollment_status)).length,
    pending_admissions: store.applicants.filter((a) => ['submitted', 'under_review', 'info_required'].includes(a.status)).length,
    awaiting_enrollment: store.applicants.filter((a) => a.status === 'accepted').length,
    pending_registrations: store.registrations.filter((r) => r.status === 'pending').length,
    programs: new Set(store.students.map((s) => s.programId)).size,
    active_affairs: store.affairsCases.filter((c) => !['resolved', 'closed'].includes(c.status)).length,
    verified_creds: store.credentials.filter((c) => c.status === 'verified').length,
    pending_sheets: store.gradeSheets.filter((gs) => gs.status !== 'published').length,
    fin_kpis: store.getFinanceKpis(),
    can_students: hasRole(u, ROLES.REGISTRAR, ROLES.UNI_ADMIN, ROLES.DEAN, ROLES.HOD, ROLES.STUDENT_AFFAIRS, ROLES.LECTURER),
    can_admissions: hasRole(u, ROLES.ADMISSIONS, ROLES.REGISTRAR, ROLES.UNI_ADMIN),
    can_finance: hasRole(u, ROLES.FINANCE, ROLES.UNI_ADMIN, ROLES.SUPER_ADMIN),
    can_affairs: hasRole(u, ROLES.STUDENT_AFFAIRS, ROLES.UNI_ADMIN, ROLES.DEAN, ROLES.SUPER_ADMIN),
    can_verification: hasRole(u, ROLES.REGISTRAR, ROLES.UNI_ADMIN, ROLES.SUPER_ADMIN, ROLES.DEAN, ROLES.HOD),
    chart_faculty: { labels: byFaculty.map((x) => x.code), data: byFaculty.map((x) => x.count) },
    chart_status: { labels: Object.keys(statusMap), data: Object.values(statusMap) },
    recent_apps: store.applicants
      .filter((a) => ['submitted', 'under_review', 'info_required', 'accepted'].includes(a.status))
      .slice(0, 6)
      .map(hydrateApplicant),
    events: hasRole(u, ROLES.SUPER_ADMIN, ROLES.UNI_ADMIN) ? store.auditEvents.slice(0, 6) : [],
  });
});

router.get('/companion/', requireAuth, (req, res) => {
  const u = req.user;
  const studentProfile = store.students.find((s) => s.userId === u.id);
  const isStudent = hasRole(u, ROLES.STUDENT) && Boolean(studentProfile);
  const todayStr = new Date().toISOString().slice(0, 10);

  if (isStudent) {
    const stu = hydrateStudent(studentProfile);
    const regs = store.registrations
      .filter((r) => r.studentId === stu.id && r.status === 'registered')
      .map((r) => ({ ...r, offering: hydrateOffering(store.offerings.find((o) => o.id === r.offeringId)) }));
    const regOfferingIds = new Set(regs.map((r) => r.offeringId));
    const sessions = store.classSessions.filter((cs) => regOfferingIds.has(cs.offeringId)).map(hydrateSession);
    const checkinCode = crypto.createHash('sha256').update(`${stu.student_number}:${todayStr}`).digest('hex').slice(0, 8).toUpperCase();
    return res.render('companion', {
      title: 'Mobile Companion',
      crumb: 'Mobile Companion',
      mode: 'student',
      student: stu,
      gpa_data: store.computeStudentGpa(stu.id),
      balance_info: store.computeStudentBalance(stu.id),
      sessions,
      checkinCode,
      offerings: [],
      gradeSheets: [],
      days: WEEKDAYS,
      selectedDay: 0,
    });
  }

  const offerings = store.offerings.filter((o) => o.lecturerId === u.id).map(hydrateOffering);
  const offeringIds = new Set(offerings.map((o) => o.id));
  const sessions = store.classSessions
    .filter((cs) => (offeringIds.size > 0 ? offeringIds.has(cs.offeringId) : true))
    .map(hydrateSession);
  const gradeSheets = store.gradeSheets
    .filter((gs) => (offeringIds.size > 0 ? offeringIds.has(gs.offeringId) : true))
    .map((gs) => ({ ...gs, offering: hydrateOffering(store.offerings.find((o) => o.id === gs.offeringId)) }));

  return res.render('companion', {
    title: 'Lecturer Mobile Workstation',
    crumb: 'Mobile Workstation',
    mode: 'lecturer',
    student: null,
    gpa_data: null,
    balance_info: null,
    sessions,
    checkinCode: null,
    offerings,
    gradeSheets,
    days: WEEKDAYS,
    selectedDay: 0,
  });
});

router.get('/companion/schedule/', requireAuth, (req, res) => {
  const selectedDay = Math.min(4, Math.max(0, Number(req.query.day ?? 0) || 0));
  const u = req.user;
  const studentProfile = store.students.find((s) => s.userId === u.id);
  let sessions;
  if (hasRole(u, ROLES.STUDENT) && studentProfile) {
    const regIds = new Set(
      store.registrations.filter((r) => r.studentId === studentProfile.id && r.status === 'registered').map((r) => r.offeringId)
    );
    sessions = store.classSessions.filter((cs) => cs.day_of_week === selectedDay && regIds.has(cs.offeringId)).map(hydrateSession);
  } else {
    const myOfferingIds = new Set(store.offerings.filter((o) => o.lecturerId === u.id).map((o) => o.id));
    sessions = store.classSessions
      .filter((cs) => cs.day_of_week === selectedDay && (myOfferingIds.size > 0 ? myOfferingIds.has(cs.offeringId) : true))
      .map(hydrateSession);
  }
  return res.render('companion', {
    title: 'Academic Schedule',
    crumb: 'Mobile Schedule',
    mode: 'schedule',
    student: studentProfile ? hydrateStudent(studentProfile) : null,
    gpa_data: null,
    balance_info: null,
    sessions,
    checkinCode: null,
    offerings: [],
    gradeSheets: [],
    days: WEEKDAYS,
    selectedDay,
  });
});

// ============================================================================
// ADMISSIONS (PUBLIC + STAFF PIPELINE)
// ============================================================================
router.get('/admissions/apply/', (req, res) => {
  return res.render('admissions_apply', {
    title: 'Apply Online',
    programs: store.programs,
    semesters: store.semesters,
    created: null,
    error: null,
  });
});

router.post('/admissions/apply/', (req, res) => {
  const full_name = String(req.body.full_name || '').trim();
  const email = String(req.body.email || '').trim().toLowerCase();
  const phone = String(req.body.phone || '').trim();
  const desiredProgramId = Number(req.body.desired_program);
  const intakeId = Number(req.body.intake) || store.semesters[0].id;
  const previous_education = String(req.body.previous_education || '').trim();

  if (!full_name || !email || !desiredProgramId) {
    return res.render('admissions_apply', {
      title: 'Apply Online',
      programs: store.programs,
      semesters: store.semesters,
      created: null,
      error: 'Full name, email, and desired program are required.',
    });
  }

  const id = store.nextId();
  const app = {
    id,
    application_number: `APP-${new Date().getFullYear()}-${String(id).padStart(4, '0')}`,
    full_name,
    email,
    phone,
    desiredProgramId,
    intakeId,
    status: 'submitted',
    documents_verified: false,
    previous_education,
    submitted_at: new Date().toISOString().slice(0, 10),
    history: [{ to_status: 'submitted', reason: 'Submitted online', at: new Date().toISOString().slice(0, 10), by: 'applicant' }],
  };
  store.applicants.unshift(app);
  store.logAudit('admission.apply', 'public', app.application_number);

  return res.render('admissions_apply', {
    title: 'Application Submitted',
    programs: store.programs,
    semesters: store.semesters,
    created: hydrateApplicant(app),
    error: null,
  });
});

router.get('/admissions/track/', (req, res) => {
  return res.render('admissions_track', {
    title: 'Track Application',
    result: null,
    error: null,
    qNum: '',
    qEmail: '',
  });
});

router.post('/admissions/track/', (req, res) => {
  const qNum = String(req.body.application_number || '').trim();
  const qEmail = String(req.body.email || '').trim().toLowerCase();
  const match = store.applicants.find(
    (a) => a.application_number.toLowerCase() === qNum.toLowerCase() && a.email.toLowerCase() === qEmail
  );
  return res.render('admissions_track', {
    title: 'Track Application',
    result: match ? hydrateApplicant(match) : null,
    error: match ? null : 'No application matches those details.',
    qNum,
    qEmail,
  });
});

router.get('/admissions/', requireRoles(ROLES.ADMISSIONS, ROLES.REGISTRAR, ROLES.UNI_ADMIN), (req, res) => {
  const q = String(req.query.q || '').trim().toLowerCase();
  const status = String(req.query.status || '');
  let list = store.applicants.map(hydrateApplicant);
  if (q) {
    list = list.filter(
      (a) => a.full_name.toLowerCase().includes(q) || a.application_number.toLowerCase().includes(q) || a.email.toLowerCase().includes(q)
    );
  }
  if (status) list = list.filter((a) => a.status === status);
  const counts = {};
  for (const st of APPLICANT_STATUSES) {
    counts[st.value] = store.applicants.filter((a) => a.status === st.value).length;
  }
  return res.render('admissions_list', {
    title: 'Admissions',
    crumb: 'Admissions',
    applicants: list,
    statuses: APPLICANT_STATUSES,
    counts,
    q,
    status,
  });
});

router.get('/admissions/:id/', requireRoles(ROLES.ADMISSIONS, ROLES.REGISTRAR, ROLES.UNI_ADMIN), (req, res) => {
  const a = store.applicants.find((x) => x.id === Number(req.params.id));
  if (!a) return res.status(404).render('error', { title: 'Not Found', crumb: 'Admissions', code: 404, heading: 'Applicant not found', message: '' });
  return res.render('admissions_detail', {
    title: a.full_name,
    crumb: `Admissions / ${a.application_number}`,
    a: hydrateApplicant(a),
    can_enroll: a.status === 'accepted' && hasRole(req.user, ROLES.REGISTRAR, ROLES.UNI_ADMIN),
  });
});

router.post('/admissions/:id/', requireRoles(ROLES.ADMISSIONS, ROLES.REGISTRAR, ROLES.UNI_ADMIN), (req, res) => {
  const a = store.applicants.find((x) => x.id === Number(req.params.id));
  if (!a) return res.redirect('/admissions/');

  if (req.body.action === 'verify_docs') {
    a.documents_verified = req.body.documents_verified === 'on';
    store.logAudit('admission.review', req.user.email, a.application_number, `documents_verified=${a.documents_verified}`);
    flash(req, 'success', 'Document verification status updated.');
  } else if (req.body.action === 'transition') {
    const to = String(req.body.to || '');
    const reason = String(req.body.reason || '').trim();
    const allowed = APPLICANT_TRANSITIONS[a.status] || [];
    if (!allowed.includes(to)) {
      flash(req, 'error', `Invalid status transition from ${a.status} to ${to}.`);
    } else if (to === 'accepted' && !a.documents_verified) {
      flash(req, 'error', 'Documents must be verified before accepting an applicant.');
    } else {
      a.status = to;
      a.history.unshift({ to_status: to, reason: reason || 'Reviewed', at: new Date().toISOString().slice(0, 10), by: req.user.email });
      store.logAudit('admission.transition', req.user.email, a.application_number, `${to}: ${reason}`);
      flash(req, 'success', `Application moved to ${to.replace(/_/g, ' ')}.`);
    }
  } else if (req.body.action === 'enroll') {
    if (!hasRole(req.user, ROLES.REGISTRAR, ROLES.UNI_ADMIN)) {
      flash(req, 'error', 'Only the Registrar or University Admin may enroll accepted applicants.');
    } else if (a.status !== 'accepted') {
      flash(req, 'error', 'Applicant must be accepted before enrollment.');
    } else {
      const [first, ...rest] = a.full_name.split(' ');
      const newUserId = store.nextId();
      const newUser = {
        id: newUserId,
        email: a.email,
        password: DEMO_PASSWORD,
        first_name: first || a.full_name,
        last_name: rest.join(' ') || 'Student',
        is_active: true,
        roles: [{ code: ROLES.STUDENT, name: 'Student', scope_type: 'global', scope_id: null }],
        get full_name() { return `${this.first_name} ${this.last_name}`.trim(); },
        get initials() { return `${this.first_name[0] || ''}${this.last_name[0] || ''}`.toUpperCase(); },
        get primary_role_name() { return 'Student'; },
      };
      store.users.push(newUser);
      const stuId = store.students.length + 1;
      const stu = {
        id: stuId,
        userId: newUserId,
        student_number: `${new Date().getFullYear()}${String(stuId).padStart(5, '0')}`,
        programId: a.desiredProgramId,
        intakeId: a.intakeId,
        admission_date: new Date().toISOString().slice(0, 10),
        enrollment_status: 'enrolled',
        current_academic_level: 100,
        phone: a.phone,
        financial_hold: false,
        financial_hold_reason: '',
        completedCourses: [],
        statusHistory: [{ to_status: 'enrolled', reason: `Enrolled from ${a.application_number}`, at: new Date().toISOString().slice(0, 10) }],
      };
      store.students.push(stu);
      a.status = 'enrolled';
      a.history.unshift({ to_status: 'enrolled', reason: `Student ${stu.student_number}`, at: new Date().toISOString().slice(0, 10), by: req.user.email });
      store.logAudit('admission.enroll', req.user.email, stu.student_number, a.application_number);
      flash(req, 'success', `Enrolled as student ${stu.student_number}.`);
      return res.redirect(`/students/${stu.id}/`);
    }
  }
  return res.redirect(`/admissions/${a.id}/`);
});

// ============================================================================
// STUDENTS & DIGITAL ACADEMIC ID
// ============================================================================
router.get(
  '/students/',
  requireRoles(ROLES.REGISTRAR, ROLES.UNI_ADMIN, ROLES.DEAN, ROLES.HOD, ROLES.STUDENT_AFFAIRS, ROLES.LECTURER),
  (req, res) => {
    const q = String(req.query.q || '').trim().toLowerCase();
    const faculty = String(req.query.faculty || '');
    const program = String(req.query.program || '');
    const status = String(req.query.status || '');

    let list = studentsFor(req.user).map(hydrateStudent);
    if (q) {
      list = list.filter(
        (s) =>
          s.student_number.toLowerCase().includes(q) ||
          s.user.full_name.toLowerCase().includes(q) ||
          s.user.email.toLowerCase().includes(q)
      );
    }
    if (faculty) list = list.filter((s) => String(s.faculty?.id) === faculty);
    if (program) list = list.filter((s) => String(s.programId) === program);
    if (status) list = list.filter((s) => s.enrollment_status === status);

    return res.render('students_list', {
      title: 'Students',
      crumb: 'Students',
      students: list,
      faculties: store.faculties,
      programs: store.programs,
      statuses: STUDENT_STATUSES,
      q,
      f: { faculty, program, status },
      can_export: hasRole(req.user, ROLES.REGISTRAR, ROLES.UNI_ADMIN),
    });
  }
);

router.get('/students/export/', requireRoles(ROLES.REGISTRAR, ROLES.UNI_ADMIN), (req, res) => {
  const list = studentsFor(req.user).map(hydrateStudent);
  store.logAudit('export.students', req.user.email, 'students.csv', `rows=${list.length}`);
  const lines = ['Student Number,Name,Email,Program,Department,Status,Level'];
  for (const s of list) {
    lines.push([s.student_number, `"${s.user.full_name}"`, s.user.email, s.program?.code, s.department?.code, s.enrollment_status, s.current_academic_level].join(','));
  }
  res.setHeader('Content-Type', 'text/csv');
  res.setHeader('Content-Disposition', 'attachment; filename="students.csv"');
  return res.send(lines.join('\n'));
});

function renderDigitalId(req, res, student) {
  const stu = hydrateStudent(student);
  const gpa_data = store.computeStudentGpa(stu.id);
  const proof_digest = crypto.createHash('sha256').update(`UOS-ID-${stu.student_number}-${stu.admission_date}`).digest('hex').toUpperCase();
  const active_regs = store.registrations
    .filter((r) => r.studentId === stu.id && r.status === 'registered')
    .map((r) => hydrateOffering(store.offerings.find((o) => o.id === r.offeringId)));
  const is_active_pass = ['enrolled', 'active'].includes(stu.enrollment_status);
  const access_zones = [
    { name: 'Campus Turnstiles & Main Gate', code: 'GATE-NFC', granted: is_active_pass },
    { name: 'University Research Library', code: 'LIB-24H', granted: is_active_pass },
    { name: `${stu.department?.code || 'DEPT'} Department Labs`, code: 'LAB-SEC', granted: is_active_pass && active_regs.length > 0 },
    { name: 'Examination Hall Clearance', code: 'EXAM-OK', granted: is_active_pass && !stu.financial_hold },
  ];

  return res.render('digital_id', {
    title: 'Digital Academic ID',
    crumb: 'Digital Academic ID',
    s: stu,
    gpa_data,
    ledger_proof: `#${proof_digest.slice(0, 3)}-${proof_digest.slice(3, 6)}`,
    proof_digest,
    active_regs,
    access_zones,
    is_active_pass,
  });
}

router.get('/students/digital-id/', requireAuth, (req, res) => {
  const s = store.students.find((x) => x.userId === req.user.id);
  if (!s) return res.status(403).render('error', { title: 'Access Denied', crumb: 'Digital ID', code: 403, heading: 'Student profile required', message: 'Digital Academic ID is available for enrolled students.' });
  return renderDigitalId(req, res, s);
});

router.get('/students/:id/id-card/', requireAuth, (req, res) => {
  const allowed = studentsFor(req.user);
  const s = allowed.find((x) => x.id === Number(req.params.id));
  if (!s) return res.status(404).render('error', { title: 'Not Found', crumb: 'Digital ID', code: 404, heading: 'Student not found', message: '' });
  return renderDigitalId(req, res, s);
});

router.get('/students/:id/', requireAuth, (req, res) => {
  const allowed = studentsFor(req.user);
  const s = allowed.find((x) => x.id === Number(req.params.id));
  if (!s) return res.status(404).render('error', { title: 'Not Found', crumb: 'Students', code: 404, heading: 'Student not found', message: 'Student record does not exist or is outside your institutional scope.' });
  const stu = hydrateStudent(s);
  const regs = store.registrations
    .filter((r) => r.studentId === stu.id)
    .map((r) => ({ ...r, offering: hydrateOffering(store.offerings.find((o) => o.id === r.offeringId)) }));
  return res.render('student_detail', {
    title: stu.user.full_name,
    crumb: `Students / ${stu.student_number}`,
    s: stu,
    regs,
    gpa_data: store.computeStudentGpa(stu.id),
    balance_info: store.computeStudentBalance(stu.id),
    can_status: hasRole(req.user, ROLES.REGISTRAR, ROLES.UNI_ADMIN),
    statuses: STUDENT_STATUSES,
  });
});

router.post('/students/:id/status/', requireRoles(ROLES.REGISTRAR, ROLES.UNI_ADMIN), (req, res) => {
  const s = store.students.find((x) => x.id === Number(req.params.id));
  if (!s) return res.redirect('/students/');
  const newStatus = String(req.body.new_status || '');
  const reason = String(req.body.reason || '').trim();
  if (s.enrollment_status === 'withdrawn') {
    flash(req, 'error', 'Withdrawal is final and cannot be reversed.');
  } else if (newStatus) {
    s.enrollment_status = newStatus;
    s.statusHistory.unshift({ to_status: newStatus, reason: reason || 'Updated by registrar', at: new Date().toISOString().slice(0, 10) });
    if (newStatus === 'withdrawn') {
      for (const r of store.registrations) {
        if (r.studentId === s.id && ['pending', 'registered'].includes(r.status)) r.status = 'dropped';
      }
    }
    store.logAudit('student.status', req.user.email, s.student_number, `${newStatus}: ${reason}`);
    flash(req, 'success', `Student status updated to ${newStatus}.`);
  }
  return res.redirect(`/students/${s.id}/`);
});

// ============================================================================
// ACADEMICS, COURSE REGISTRATION & TIMETABLE
// ============================================================================
router.get('/academics/', requireRoles(ROLES.UNI_ADMIN, ROLES.REGISTRAR, ROLES.DEAN, ROLES.HOD, ROLES.LECTURER), (req, res) => {
  let courses = store.courses.map((c) => ({
    ...c,
    department: store.departments.find((d) => d.id === c.departmentId),
    prereqCodes: c.prerequisites.map((pid) => store.courses.find((x) => x.id === pid)?.code).filter(Boolean),
  }));
  if (hasRole(req.user, ROLES.HOD) && !hasRole(req.user, ROLES.UNI_ADMIN, ROLES.REGISTRAR)) {
    const deptIds = req.user.roles.filter((r) => r.code === ROLES.HOD).map((r) => r.scope_id);
    courses = courses.filter((c) => deptIds.includes(c.departmentId));
  }
  const offerings = store.offerings.map(hydrateOffering);
  return res.render('academics_list', {
    title: 'Academics',
    crumb: 'Academics',
    courses,
    offerings,
    semester: activeSemester(),
  });
});

router.get('/registration/', requireRoles(ROLES.STUDENT, ROLES.REGISTRAR, ROLES.HOD, ROLES.UNI_ADMIN, ROLES.DEAN), (req, res) => {
  const isStudent = hasRole(req.user, ROLES.STUDENT);
  const stu = isStudent ? store.students.find((s) => s.userId === req.user.id) : null;
  const offerings = store.offerings.map(hydrateOffering);
  const myRegs = stu
    ? store.registrations
        .filter((r) => r.studentId === stu.id && ['registered', 'pending'].includes(r.status))
        .map((r) => ({ ...r, offering: hydrateOffering(store.offerings.find((o) => o.id === r.offeringId)) }))
    : store.registrations.map((r) => ({
        ...r,
        student: hydrateStudent(store.students.find((s) => s.id === r.studentId)),
        offering: hydrateOffering(store.offerings.find((o) => o.id === r.offeringId)),
      }));

  return res.render('registration', {
    title: 'Course Registration',
    crumb: 'Course Registration',
    isStudent,
    student: stu ? hydrateStudent(stu) : null,
    offerings,
    regs: myRegs,
    semester: activeSemester(),
  });
});

router.post('/registration/register/:offeringId/', requireRoles(ROLES.STUDENT), (req, res) => {
  const stu = store.students.find((s) => s.userId === req.user.id);
  const off = hydrateOffering(store.offerings.find((o) => o.id === Number(req.params.offeringId)));
  if (!stu || !off) return res.status(404).send('Offering not found');

  const errors = [];
  if (store.institution.block_registration_on_hold && stu.financial_hold) {
    errors.push('Registration blocked due to active financial hold.');
  }
  if (store.registrations.some((r) => r.studentId === stu.id && r.offeringId === off.id && ['registered', 'pending'].includes(r.status))) {
    errors.push('Already registered for this course offering.');
  }
  if (off.regCount >= off.capacity) {
    errors.push('Offering has reached maximum seat capacity.');
  }
  const completedIds = new Set(stu.completedCourses.filter((c) => c.passed).map((c) => c.courseId));
  for (const preId of off.course.prerequisites) {
    if (!completedIds.has(preId)) {
      const pre = store.courses.find((c) => c.id === preId);
      errors.push(`Missing prerequisite: ${pre?.code || preId}.`);
    }
  }
  // Check timetable overlap
  const myLiveOfferingIds = new Set(
    store.registrations.filter((r) => r.studentId === stu.id && r.status === 'registered').map((r) => r.offeringId)
  );
  const targetSessions = store.classSessions.filter((cs) => cs.offeringId === off.id);
  const mySessions = store.classSessions.filter((cs) => myLiveOfferingIds.has(cs.offeringId));
  for (const ts of targetSessions) {
    if (mySessions.some((ms) => ms.day_of_week === ts.day_of_week && ms.start_time < ts.end_time && ts.start_time < ms.end_time)) {
      errors.push('Timetable conflict detected with an existing registered course.');
      break;
    }
  }

  if (errors.length > 0) {
    flash(req, 'error', errors.join(' '));
  } else {
    const status = store.institution.registration_approval === 'registrar' ? 'pending' : 'registered';
    store.registrations.push({
      id: store.nextId(),
      studentId: stu.id,
      offeringId: off.id,
      status,
      created_at: new Date().toISOString().slice(0, 10),
    });
    store.logAudit('registration.create', req.user.email, `${stu.student_number}:${off.course.code}`);
    flash(req, 'success', `Registered for ${off.course.code} (${status}).`);
  }
  return res.redirect('/registration/');
});

router.post('/registration/drop/:regId/', requireAuth, (req, res) => {
  const reg = store.registrations.find((r) => r.id === Number(req.params.regId));
  if (!reg) return res.redirect('/registration/');
  const stu = store.students.find((s) => s.id === reg.studentId);
  if (hasRole(req.user, ROLES.STUDENT) && stu?.userId !== req.user.id) {
    return res.status(403).send('Forbidden');
  }
  reg.status = 'dropped';
  store.logAudit('registration.drop', req.user.email, `Reg:${reg.id}`);
  flash(req, 'info', 'Course dropped (audit history preserved).');
  return res.redirect('/registration/');
});

router.get('/timetable/', requireAuth, (req, res) => {
  const u = req.user;
  const studentProfile = store.students.find((s) => s.userId === u.id);
  let sessions;
  if (hasRole(u, ROLES.STUDENT) && studentProfile) {
    const regIds = new Set(
      store.registrations.filter((r) => r.studentId === studentProfile.id && r.status === 'registered').map((r) => r.offeringId)
    );
    sessions = store.classSessions.filter((cs) => regIds.has(cs.offeringId)).map(hydrateSession);
  } else if (hasRole(u, ROLES.LECTURER) && !hasRole(u, ROLES.UNI_ADMIN, ROLES.REGISTRAR)) {
    const offIds = new Set(store.offerings.filter((o) => o.lecturerId === u.id).map((o) => o.id));
    sessions = store.classSessions.filter((cs) => offIds.has(cs.offeringId)).map(hydrateSession);
  } else {
    sessions = store.classSessions.map(hydrateSession);
  }

  const byDay = WEEKDAYS.map((d) => ({
    ...d,
    sessions: sessions.filter((s) => s.day_of_week === d.idx).sort((a, b) => a.start_time.localeCompare(b.start_time)),
  }));

  return res.render('timetable', {
    title: 'Timetable',
    crumb: 'Timetable',
    byDay,
    rooms: store.rooms,
    semester: activeSemester(),
  });
});

// ============================================================================
// ATTENDANCE & EXAMINATIONS
// ============================================================================
router.get(
  '/attendance/',
  requireRoles(ROLES.STUDENT, ROLES.LECTURER, ROLES.HOD, ROLES.DEAN, ROLES.REGISTRAR, ROLES.STUDENT_AFFAIRS, ROLES.UNI_ADMIN),
  (req, res) => {
    const isStudent = hasRole(req.user, ROLES.STUDENT);
    if (isStudent) {
      const stu = store.students.find((s) => s.userId === req.user.id);
      const regs = store.registrations
        .filter((r) => r.studentId === stu?.id && r.status === 'registered')
        .map((r) => ({
          offering: hydrateOffering(store.offerings.find((o) => o.id === r.offeringId)),
          ...store.computeAttendanceRate(stu.id, r.offeringId),
        }));
      return res.render('attendance', {
        title: 'Attendance',
        crumb: 'Attendance',
        isStudent: true,
        studentRates: regs,
        sessions: [],
        offerings: [],
      });
    }

    const myOfferings =
      hasRole(req.user, ROLES.LECTURER) && !hasRole(req.user, ROLES.UNI_ADMIN, ROLES.REGISTRAR, ROLES.DEAN, ROLES.HOD)
        ? store.offerings.filter((o) => o.lecturerId === req.user.id)
        : store.offerings;
    const offIds = new Set(myOfferings.map((o) => o.id));
    const sessions = store.attendanceSessions
      .filter((s) => offIds.has(s.offeringId))
      .map((s) => {
        const recs = store.attendanceRecords
          .filter((r) => r.sessionId === s.id)
          .map((r) => ({ ...r, student: hydrateStudent(store.students.find((st) => st.id === r.studentId)) }));
        return { ...s, offering: hydrateOffering(store.offerings.find((o) => o.id === s.offeringId)), records: recs };
      });

    return res.render('attendance', {
      title: 'Attendance',
      crumb: 'Attendance',
      isStudent: false,
      studentRates: [],
      sessions,
      offerings: myOfferings.map(hydrateOffering),
    });
  }
);

router.post('/attendance/correct/', requireRoles(ROLES.LECTURER, ROLES.HOD, ROLES.REGISTRAR, ROLES.UNI_ADMIN), (req, res) => {
  const rec = store.attendanceRecords.find((r) => r.id === Number(req.body.record_id));
  const newStatus = String(req.body.new_status || '');
  const reason = String(req.body.reason || '').trim();
  if (!rec) return res.redirect('/attendance/');
  if (!reason) {
    flash(req, 'error', 'A documented reason is required to correct an attendance record.');
  } else {
    rec.corrections.push({ old_status: rec.status, new_status: newStatus, reason, by: req.user.email, at: new Date().toISOString() });
    rec.status = newStatus;
    store.logAudit('attendance.correct', req.user.email, `Record:${rec.id}`, `${newStatus}: ${reason}`);
    flash(req, 'success', 'Attendance record updated and original entry preserved.');
  }
  return res.redirect('/attendance/');
});

router.get('/examinations/', requireRoles(ROLES.LECTURER, ROLES.HOD, ROLES.DEAN, ROLES.REGISTRAR, ROLES.UNI_ADMIN), (req, res) => {
  const sheets = store.gradeSheets.map((gs) => ({
    ...gs,
    offering: hydrateOffering(store.offerings.find((o) => o.id === gs.offeringId)),
    rows: gs.grades.map((g) => ({ ...g, student: hydrateStudent(store.students.find((s) => s.id === g.studentId)) })),
  }));
  return res.render('examinations', {
    title: 'Examinations & Results',
    crumb: 'Examinations',
    mode: 'sheets',
    sheets,
    student: null,
    results: [],
    gpa_data: null,
  });
});

router.post('/examinations/:id/advance/', requireRoles(ROLES.LECTURER, ROLES.HOD, ROLES.DEAN, ROLES.REGISTRAR, ROLES.UNI_ADMIN), (req, res) => {
  const sheet = store.gradeSheets.find((gs) => gs.id === Number(req.params.id));
  if (!sheet) return res.redirect('/examinations/');
  const order = ['draft', 'submitted', 'endorsed', 'approved', 'published'];
  const idx = order.indexOf(sheet.status);
  if (idx >= 0 && idx < order.length - 1) {
    sheet.status = order[idx + 1];
    if (sheet.status === 'published') {
      for (const g of sheet.grades) {
        g.is_published = true;
        const band = scoreToBand(g.total_score);
        g.letter_grade = band.letter;
        g.points = band.points;
      }
    }
    store.logAudit('examinations.workflow', req.user.email, `GradeSheet:${sheet.id}`, `status=${sheet.status}`);
    flash(req, 'success', `Grade sheet advanced to ${sheet.status}.`);
  }
  return res.redirect('/examinations/');
});

router.get('/examinations/my-results/', requireRoles(ROLES.STUDENT), (req, res) => {
  const stu = hydrateStudent(store.students.find((s) => s.userId === req.user.id));
  const results = [];
  for (const gs of store.gradeSheets) {
    if (gs.status !== 'published') continue;
    const g = gs.grades.find((x) => x.studentId === stu.id);
    if (g) {
      results.push({ ...g, offering: hydrateOffering(store.offerings.find((o) => o.id === gs.offeringId)) });
    }
  }
  return res.render('examinations', {
    title: 'My Results',
    crumb: 'My Results',
    mode: 'student_results',
    sheets: [],
    student: stu,
    results,
    gpa_data: store.computeStudentGpa(stu.id),
  });
});

router.get('/examinations/transcript/', requireRoles(ROLES.STUDENT, ROLES.REGISTRAR, ROLES.UNI_ADMIN, ROLES.DEAN, ROLES.HOD), (req, res) => {
  const stuObj = hasRole(req.user, ROLES.STUDENT)
    ? store.students.find((s) => s.userId === req.user.id)
    : store.students.find((s) => s.id === Number(req.query.student || 1)) || store.students[0];
  const stu = hydrateStudent(stuObj);
  const results = [];
  for (const comp of stu.completedCourses) {
    const course = store.courses.find((c) => c.id === comp.courseId);
    results.push({ course, semester: 'Prior Term', letter_grade: comp.grade, points: comp.points, total_score: '—' });
  }
  for (const gs of store.gradeSheets) {
    if (gs.status !== 'published') continue;
    const g = gs.grades.find((x) => x.studentId === stu.id);
    if (g) {
      const off = hydrateOffering(store.offerings.find((o) => o.id === gs.offeringId));
      results.push({ course: off.course, semester: off.semester?.name, letter_grade: g.letter_grade, points: g.points, total_score: g.total_score });
    }
  }
  return res.render('examinations', {
    title: 'Official Transcript',
    crumb: 'Academic Transcript',
    mode: 'transcript',
    sheets: [],
    student: stu,
    results,
    gpa_data: store.computeStudentGpa(stu.id),
    allStudents: hasRole(req.user, ROLES.STUDENT) ? [] : store.students.map(hydrateStudent),
  });
});

// ============================================================================
// FINANCE & BILLING
// ============================================================================
router.get('/finance/', requireRoles(ROLES.FINANCE, ROLES.UNI_ADMIN, ROLES.SUPER_ADMIN), (req, res) => {
  const invoices = store.invoices.map((inv) => ({
    ...inv,
    student: hydrateStudent(store.students.find((s) => s.id === inv.studentId)),
    balance: Math.max(0, inv.total_amount - inv.amount_paid),
  }));
  const payments = store.payments.map((p) => ({
    ...p,
    student: hydrateStudent(store.students.find((s) => s.id === p.studentId)),
  }));
  return res.render('finance', {
    title: 'Finance & Invoicing',
    crumb: 'Finance',
    mode: 'ledger',
    kpis: store.getFinanceKpis(),
    invoices,
    payments,
    student: null,
    balance_info: null,
  });
});

router.post('/finance/payment/', requireRoles(ROLES.FINANCE, ROLES.UNI_ADMIN), (req, res) => {
  const inv = store.invoices.find((i) => i.id === Number(req.body.invoice_id));
  const amount = Number(req.body.amount || 0);
  const method = String(req.body.method || 'WIRE');
  const reference = String(req.body.reference || `PAY-${Date.now()}`).trim();
  if (!inv || amount <= 0) {
    flash(req, 'error', 'Enter a valid payment amount.');
    return res.redirect('/finance/');
  }
  inv.amount_paid = Number((inv.amount_paid + amount).toFixed(2));
  inv.status = inv.amount_paid >= inv.total_amount ? 'paid' : 'partial';
  store.payments.unshift({
    id: store.nextId(),
    studentId: inv.studentId,
    invoiceId: inv.id,
    amount,
    method,
    reference,
    status: 'cleared',
    paid_at: new Date().toISOString().slice(0, 10),
    recordedById: req.user.id,
  });
  const stu = store.students.find((s) => s.id === inv.studentId);
  const bal = store.computeStudentBalance(inv.studentId);
  if (stu && bal.current_balance <= 0 && stu.financial_hold) {
    stu.financial_hold = false;
    stu.financial_hold_reason = '';
    store.logAudit('finance.hold_cleared', req.user.email, stu.student_number, 'Auto-cleared upon full settlement');
  }
  store.logAudit('finance.payment', req.user.email, inv.invoice_number, `$${amount.toFixed(2)} via ${method}`);
  flash(req, 'success', `Recorded $${amount.toFixed(2)} payment for ${inv.invoice_number}.`);
  return res.redirect('/finance/');
});

router.get('/finance/my-statement/', requireRoles(ROLES.STUDENT), (req, res) => {
  const stu = hydrateStudent(store.students.find((s) => s.userId === req.user.id));
  const balance_info = store.computeStudentBalance(stu.id);
  const payments = store.payments.filter((p) => p.studentId === stu.id);
  return res.render('finance', {
    title: 'Fee Statement & Billing',
    crumb: 'Fee Statement',
    mode: 'statement',
    kpis: null,
    invoices: balance_info.invoices.map((inv) => ({ ...inv, balance: Math.max(0, inv.total_amount - inv.amount_paid) })),
    payments,
    student: stu,
    balance_info,
  });
});

// ============================================================================
// STUDENT AFFAIRS
// ============================================================================
router.get('/affairs/', requireRoles(ROLES.STUDENT_AFFAIRS, ROLES.UNI_ADMIN, ROLES.DEAN, ROLES.SUPER_ADMIN), (req, res) => {
  const cases = store.affairsCases.map((c) => ({
    ...c,
    student: hydrateStudent(store.students.find((s) => s.id === c.studentId)),
  }));
  const grantsTotal = store.affairsCases.reduce((sum, c) => sum + (c.grant_amount_approved || 0), 0);
  return res.render('affairs', {
    title: 'Student Affairs',
    crumb: 'Student Affairs',
    mode: 'ledger',
    cases,
    grantsTotal,
    students: store.students.map(hydrateStudent),
  });
});

router.get('/affairs/my-cases/', requireRoles(ROLES.STUDENT), (req, res) => {
  const stu = store.students.find((s) => s.userId === req.user.id);
  const cases = store.affairsCases
    .filter((c) => c.studentId === stu?.id)
    .map((c) => ({ ...c, student: hydrateStudent(stu) }));
  return res.render('affairs', {
    title: 'Welfare & Grievances',
    crumb: 'My Cases',
    mode: 'student',
    cases,
    grantsTotal: 0,
    students: [],
  });
});

router.post('/affairs/new/', requireAuth, (req, res) => {
  const isStudent = hasRole(req.user, ROLES.STUDENT);
  const stu = isStudent
    ? store.students.find((s) => s.userId === req.user.id)
    : store.students.find((s) => s.id === Number(req.body.student_id));
  const subject = String(req.body.subject || '').trim();
  const category = String(req.body.category || 'welfare');
  const priority = String(req.body.priority || 'P3');
  const description = String(req.body.description || '').trim();
  if (!stu || !subject) {
    flash(req, 'error', 'Student and subject are required.');
    return res.redirect(isStudent ? '/affairs/my-cases/' : '/affairs/');
  }
  const id = store.nextId();
  const c = {
    id,
    case_number: `CAS-${new Date().getFullYear()}-${String(id).padStart(3, '0')}`,
    studentId: stu.id,
    category,
    priority,
    subject,
    description,
    requested_relief: String(req.body.requested_relief || ''),
    status: 'submitted',
    grant_amount_approved: 0,
    assignedToId: null,
    created_at: new Date().toISOString().slice(0, 10),
    resolved_at: null,
    notes: [],
  };
  store.affairsCases.unshift(c);
  store.logAudit('affairs.create', req.user.email, c.case_number, subject);
  flash(req, 'success', `Case ${c.case_number} filed.`);
  return res.redirect(isStudent ? '/affairs/my-cases/' : '/affairs/');
});

// ============================================================================
// DOCUMENT VERIFICATION & PUBLIC REGISTRY
// ============================================================================
router.get('/verification/public/', (req, res) => {
  const q = String(req.query.q || '').trim();
  let result = null;
  if (q) {
    result = store.verifyCredential(q, 'Public Lookup', 'employer', 'public_registry');
  }
  return res.render('verification_public', {
    title: 'Public Credential Verification',
    latestBlock: store.getLatestBlock(),
    result,
    cred: result?.cred ? hydrateCredential(result.cred) : null,
    q,
    requester_name: '',
    requester_category: 'employer',
  });
});

router.post('/verification/public/', (req, res) => {
  const q = String(req.body.q || '').trim();
  const requester_name = String(req.body.requester_name || '').trim() || 'Public Verifier';
  const requester_category = String(req.body.requester_category || 'employer');
  const result = q ? store.verifyCredential(q, requester_name, requester_category, 'public_registry') : null;
  return res.render('verification_public', {
    title: 'Public Credential Verification',
    latestBlock: store.getLatestBlock(),
    result,
    cred: result?.cred ? hydrateCredential(result.cred) : null,
    q,
    requester_name,
    requester_category,
  });
});

router.get('/verification/receipt/:serial.json', (req, res) => {
  const cred = store.credentials.find((c) => c.serial_number === req.params.serial);
  if (!cred) return res.status(404).json({ error: 'Credential not found' });
  const h = hydrateCredential(cred);
  return res.json({
    '@context': ['https://www.w3.org/ns/credentials/v2'],
    id: `urn:uos:credential:${h.serial_number}`,
    type: ['VerifiableCredential', 'UniversityAcademicCredential'],
    issuer: store.institution.name,
    issuanceDate: h.issued_at,
    credentialSubject: {
      studentNumber: h.student.student_number,
      fullName: h.student.user.full_name,
      program: h.student.program?.name,
      credentialType: h.credential_type,
      status: h.status,
      snapshot: h.payload_snapshot,
    },
    proof: {
      type: 'SHA256LedgerAnchor',
      blockNumber: h.block_number,
      digest: `0x${h.document_hash}`,
    },
  });
});

router.get(
  '/verification/',
  requireRoles(ROLES.STUDENT, ROLES.REGISTRAR, ROLES.UNI_ADMIN, ROLES.SUPER_ADMIN, ROLES.DEAN, ROLES.HOD),
  (req, res) => {
    const isStudent = hasRole(req.user, ROLES.STUDENT);
    const stu = isStudent ? store.students.find((s) => s.userId === req.user.id) : null;
    const creds = (isStudent ? store.credentials.filter((c) => c.studentId === stu?.id) : store.credentials).map(hydrateCredential);
    const events = isStudent
      ? store.verificationEvents.filter((e) => creds.some((c) => c.id === e.credentialId))
      : store.verificationEvents;
    return res.render('verification_ledger', {
      title: 'Document Verification Ledger',
      crumb: 'Verification Ledger',
      credentials: creds,
      events: events.slice(0, 20),
      canIssue: hasRole(req.user, ROLES.REGISTRAR, ROLES.UNI_ADMIN),
      students: store.students.map(hydrateStudent),
      latestBlock: store.getLatestBlock(),
    });
  }
);

router.post('/verification/issue/', requireRoles(ROLES.REGISTRAR, ROLES.UNI_ADMIN), (req, res) => {
  const studentId = Number(req.body.student_id);
  const credential_type = String(req.body.credential_type || 'transcript');
  const recipient_name = String(req.body.recipient_name || 'Official Recipient').trim();
  const stu = store.students.find((s) => s.id === studentId);
  if (!stu) {
    flash(req, 'error', 'Select a valid student.');
    return res.redirect('/verification/');
  }
  const cred = store.issueCredential(studentId, credential_type, req.user.id, recipient_name);
  store.logAudit('credential.issued', req.user.email, cred.serial_number, `${credential_type} for ${stu.student_number}`);
  flash(req, 'success', `Issued and anchored credential ${cred.serial_number} (Block #${cred.block_number}).`);
  return res.redirect('/verification/');
});

router.post('/verification/credential/:id/revoke/', requireRoles(ROLES.REGISTRAR, ROLES.UNI_ADMIN), (req, res) => {
  const cred = store.credentials.find((c) => c.id === Number(req.params.id));
  const reason = String(req.body.reason || '').trim();
  if (!cred) return res.redirect('/verification/');
  if (!reason) {
    flash(req, 'error', 'A revocation reason is required.');
  } else {
    cred.status = 'revoked';
    cred.revocation_reason = reason;
    store.logAudit('credential.revoked', req.user.email, cred.serial_number, reason);
    flash(req, 'warning', `Credential ${cred.serial_number} revoked.`);
  }
  return res.redirect('/verification/');
});

// ============================================================================
// INSTITUTION, NOTIFICATIONS & AUDIT LOG
// ============================================================================
router.get('/institution/', requireRoles(ROLES.UNI_ADMIN, ROLES.SUPER_ADMIN), (req, res) => {
  return res.render('admin_pages', {
    title: 'Institution Structure',
    crumb: 'Institution',
    mode: 'institution',
    faculties: store.faculties,
    departments: store.departments,
    programs: store.programs,
    semesters: store.semesters,
    users: store.users,
    roles: ROLE_CATALOGUE,
    auditEvents: store.auditEvents,
    notifications: [],
  });
});

router.get('/notifications/', requireAuth, (req, res) => {
  const mine = store.notifications.filter((n) => n.userId === req.user.id);
  for (const n of mine) n.read = true;
  return res.render('admin_pages', {
    title: 'Notifications',
    crumb: 'Notifications',
    mode: 'notifications',
    notifications: mine,
    faculties: [],
    departments: [],
    programs: [],
    semesters: [],
    users: [],
    roles: [],
    auditEvents: [],
  });
});

router.get('/audit/', requireRoles(ROLES.UNI_ADMIN, ROLES.SUPER_ADMIN), (req, res) => {
  return res.render('admin_pages', {
    title: 'Audit Logs',
    crumb: 'Audit Logs',
    mode: 'audit',
    auditEvents: store.auditEvents,
    faculties: [],
    departments: [],
    programs: [],
    semesters: [],
    users: [],
    roles: [],
    notifications: [],
  });
});
