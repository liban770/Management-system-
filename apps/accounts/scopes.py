"""Institutional scope resolution for Dean / Head of Department / etc."""
from .roles import DEAN, HOD, REGISTRAR, STUDENT_AFFAIRS, UNI_ADMIN

GLOBAL_ROLES = (UNI_ADMIN, REGISTRAR, STUDENT_AFFAIRS)


def has_global_scope(user):
    return user.has_role(*GLOBAL_ROLES)


def scoped_department_ids(user):
    """Department ids a Dean/HoD may manage, derived from assignments and faculty/department leadership.

    Returns None for institution-wide roles (meaning 'all'), otherwise a set (possibly empty).
    """
    from apps.institutions.models import Department

    if has_global_scope(user):
        return None
    ids = set()
    for a in user.active_assignments():
        if a.role.code == DEAN:
            if a.scope_type == "global":
                return None
            if a.scope_type == "faculty" and a.scope_id:
                ids |= set(Department.objects.filter(faculty_id=a.scope_id).values_list("id", flat=True))
        elif a.role.code == HOD:
            if a.scope_type == "global":
                return None
            if a.scope_type == "department" and a.scope_id:
                ids.add(a.scope_id)
    if user.has_role(DEAN):
        ids |= set(Department.objects.filter(faculty__dean=user).values_list("id", flat=True))
    if user.has_role(HOD):
        ids |= set(Department.objects.filter(head=user).values_list("id", flat=True))
    return ids
