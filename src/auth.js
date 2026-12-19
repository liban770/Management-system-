import { ROLES, store } from './store.js';

export const GLOBAL_STUDENT_VIEW = [ROLES.UNI_ADMIN, ROLES.REGISTRAR, ROLES.STUDENT_AFFAIRS];
export const STAFF_ROLES = [
  ROLES.UNI_ADMIN,
  ROLES.REGISTRAR,
  ROLES.DEAN,
  ROLES.HOD,
  ROLES.LECTURER,
  ROLES.STUDENT_AFFAIRS,
  ROLES.ADMISSIONS,
  ROLES.FINANCE,
  ROLES.LIBRARIAN,
  ROLES.SUPER_ADMIN,
];

const NAV = [
  {
    section: 'Overview',
    items: [
      { label: 'Dashboard', icon: 'dashboard', href: '/', roles: null, prefix: '/' },
      { label: 'Mobile Companion', icon: 'smartphone', href: '/companion/', roles: [ROLES.STUDENT, ROLES.LECTURER, ROLES.HOD, ROLES.DEAN], prefix: '/companion' },
    ],
  },
  {
    section: 'Academic Management',
    items: [
      { label: 'Admissions', icon: 'how_to_reg', href: '/admissions/', roles: [ROLES.ADMISSIONS, ROLES.REGISTRAR, ROLES.UNI_ADMIN], prefix: '/admissions' },
      { label: 'Students', icon: 'school', href: '/students/', roles: [ROLES.REGISTRAR, ROLES.UNI_ADMIN, ROLES.DEAN, ROLES.HOD, ROLES.STUDENT_AFFAIRS, ROLES.LECTURER], prefix: '/students' },
      { label: 'Academics', icon: 'menu_book', href: '/academics/', roles: [ROLES.UNI_ADMIN, ROLES.REGISTRAR, ROLES.DEAN, ROLES.HOD, ROLES.LECTURER], prefix: '/academics' },
      { label: 'Course Registration', icon: 'checklist', href: '/registration/', roles: [ROLES.STUDENT, ROLES.REGISTRAR, ROLES.HOD, ROLES.UNI_ADMIN, ROLES.DEAN], prefix: '/registration' },
      { label: 'Timetable', icon: 'calendar_month', href: '/timetable/', roles: null, prefix: '/timetable' },
      { label: 'Attendance', icon: 'fact_check', href: '/attendance/', roles: [ROLES.STUDENT, ROLES.LECTURER, ROLES.HOD, ROLES.DEAN, ROLES.REGISTRAR, ROLES.STUDENT_AFFAIRS, ROLES.UNI_ADMIN], prefix: '/attendance' },
      { label: 'Examinations & Results', icon: 'assignment_turned_in', href: '/examinations/', roles: [ROLES.LECTURER, ROLES.HOD, ROLES.DEAN, ROLES.REGISTRAR, ROLES.UNI_ADMIN], prefix: '/examinations' },
      { label: 'My Results', icon: 'grade', href: '/examinations/my-results/', roles: [ROLES.STUDENT], prefix: '/examinations/my-results' },
      { label: 'Academic Transcripts', icon: 'verified_user', href: '/examinations/transcript/', roles: [ROLES.STUDENT, ROLES.REGISTRAR, ROLES.UNI_ADMIN, ROLES.DEAN, ROLES.HOD], prefix: '/examinations/transcript' },
      { label: 'Document Verification', icon: 'fingerprint', href: '/verification/', roles: [ROLES.STUDENT, ROLES.REGISTRAR, ROLES.UNI_ADMIN, ROLES.SUPER_ADMIN, ROLES.DEAN, ROLES.HOD], prefix: '/verification' },
      { label: 'Digital Academic ID', icon: 'badge', href: '/students/digital-id/', roles: [ROLES.STUDENT], prefix: '/students/digital-id' },
      { label: 'Fee Statement & Billing', icon: 'receipt_long', href: '/finance/my-statement/', roles: [ROLES.STUDENT], prefix: '/finance/my-statement' },
      { label: 'Welfare & Grievances', icon: 'support_agent', href: '/affairs/my-cases/', roles: [ROLES.STUDENT], prefix: '/affairs/my-cases' },
    ],
  },
  {
    section: 'Administration',
    items: [
      { label: 'Student Affairs', icon: 'diversity_3', href: '/affairs/', roles: [ROLES.STUDENT_AFFAIRS, ROLES.UNI_ADMIN, ROLES.DEAN, ROLES.SUPER_ADMIN], prefix: '/affairs' },
      { label: 'Finance & Invoicing', icon: 'payments', href: '/finance/', roles: [ROLES.FINANCE, ROLES.UNI_ADMIN, ROLES.SUPER_ADMIN], prefix: '/finance' },
      { label: 'Institution', icon: 'account_balance', href: '/institution/', roles: [ROLES.UNI_ADMIN, ROLES.SUPER_ADMIN], prefix: '/institution' },
      { label: 'Users & Roles', icon: 'admin_panel_settings', href: '/accounts/users/', roles: [ROLES.UNI_ADMIN, ROLES.SUPER_ADMIN], prefix: '/accounts/users' },
      { label: 'Permission Matrix', icon: 'grid_view', href: '/accounts/matrix/', roles: [ROLES.UNI_ADMIN, ROLES.SUPER_ADMIN], prefix: '/accounts/matrix' },
      { label: 'Audit Logs', icon: 'receipt_long', href: '/audit/', roles: [ROLES.UNI_ADMIN, ROLES.SUPER_ADMIN], prefix: '/audit' },
    ],
  },
];

export function hasRole(user, ...roles) {
  if (!user) return false;
  return user.roles.some((r) => roles.includes(r.code));
}

export function navFor(user, currentPath) {
  if (!user) return [];
  const out = [];
  for (const sec of NAV) {
    const items = [];
    for (const it of sec.items) {
      if (it.roles === null || hasRole(user, ...it.roles)) {
        const active = it.prefix === '/' ? currentPath === '/' : currentPath.startsWith(it.prefix);
        items.push({ ...it, active });
      }
    }
    if (items.length > 0) {
      out.push({ section: sec.section, items });
    }
  }
  return out;
}

export function studentsFor(user) {
  if (!user) return [];
  if (hasRole(user, ...GLOBAL_STUDENT_VIEW)) {
    return store.students;
  }
  if (hasRole(user, ROLES.DEAN)) {
    const facIds = user.roles.filter((r) => r.code === ROLES.DEAN && r.scope_type === 'faculty').map((r) => r.scope_id);
    const deptIds = store.departments.filter((d) => facIds.includes(d.facultyId)).map((d) => d.id);
    const progIds = store.programs.filter((p) => deptIds.includes(p.departmentId)).map((p) => p.id);
    return store.students.filter((s) => progIds.includes(s.programId));
  }
  if (hasRole(user, ROLES.HOD)) {
    const deptIds = user.roles.filter((r) => r.code === ROLES.HOD && r.scope_type === 'department').map((r) => r.scope_id);
    const progIds = store.programs.filter((p) => deptIds.includes(p.departmentId)).map((p) => p.id);
    return store.students.filter((s) => progIds.includes(s.programId));
  }
  if (hasRole(user, ROLES.LECTURER)) {
    const myOfferingIds = new Set(store.offerings.filter((o) => o.lecturerId === user.id).map((o) => o.id));
    const myStudentIds = new Set(
      store.registrations.filter((r) => r.status === 'registered' && myOfferingIds.has(r.offeringId)).map((r) => r.studentId)
    );
    return store.students.filter((s) => myStudentIds.has(s.id));
  }
  if (hasRole(user, ROLES.STUDENT)) {
    return store.students.filter((s) => s.userId === user.id);
  }
  return [];
}

// Login lockout tracking (5 failures -> 15 min lockout)
const loginFailures = new Map();
const MAX_FAILURES = 5;
const LOCKOUT_MS = 15 * 60 * 1000;

export function isLockedOut(email) {
  const key = String(email || '').toLowerCase();
  const entry = loginFailures.get(key);
  if (!entry) return false;
  if (entry.until && Date.now() < entry.until) return true;
  if (entry.until && Date.now() >= entry.until) {
    loginFailures.delete(key);
    return false;
  }
  return false;
}

export function recordLoginFailure(email) {
  const key = String(email || '').toLowerCase();
  const entry = loginFailures.get(key) || { count: 0, until: 0 };
  entry.count += 1;
  if (entry.count >= MAX_FAILURES) {
    entry.until = Date.now() + LOCKOUT_MS;
  }
  loginFailures.set(key, entry);
}

export function clearLoginFailures(email) {
  loginFailures.delete(String(email || '').toLowerCase());
}

export function requireAuth(req, res, next) {
  if (!req.user) {
    const nextUrl = encodeURIComponent(req.originalUrl || '/');
    return res.redirect(`/accounts/login/?next=${nextUrl}`);
  }
  return next();
}

export function requireRoles(...roles) {
  return (req, res, next) => {
    if (!req.user) {
      const nextUrl = encodeURIComponent(req.originalUrl || '/');
      return res.redirect(`/accounts/login/?next=${nextUrl}`);
    }
    if (!hasRole(req.user, ...roles)) {
      return res.status(403).render('error', {
        title: 'Access Denied',
        crumb: '403 Forbidden',
        code: 403,
        heading: 'Permission denied',
        message: 'Your current institutional role does not have access to this workspace.',
      });
    }
    return next();
  };
}

export function flash(req, type, text) {
  if (!req.session.messages) req.session.messages = [];
  req.session.messages.push({ type, text });
}
