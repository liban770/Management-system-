from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.urls import path

from apps.accounts import roles as R
from apps.audit import services as audit
from apps.core.crud import Crud, crud_urls
from apps.core.permissions import require_roles

from .forms import (AcademicYearForm, DepartmentForm, FacultyForm, ProfileForm, ProgramForm, SemesterForm)
from .models import AcademicProgram, AcademicYear, Department, Faculty, InstitutionProfile, Semester

ADMIN = (R.UNI_ADMIN,)
READ = (R.UNI_ADMIN, R.SUPER_ADMIN, R.REGISTRAR, R.DEAN, R.HOD)

CRUDS = [
    Crud("faculty", Faculty, FacultyForm, "Faculties", "Faculty", app="institutions", manage_roles=ADMIN, view_roles=READ,
         columns=[("Code", "code"), ("Name", "name"), ("Dean", "dean"), ("Departments", lambda o: o.departments.count()),
                  ("Status", "status", "badge")], search=("name", "code"), filters=("status",), select_related=("dean",)),
    Crud("department", Department, DepartmentForm, "Departments", "Department", app="institutions", manage_roles=ADMIN, view_roles=READ,
         columns=[("Code", "code"), ("Name", "name"), ("Faculty", "faculty"), ("Head", "head"), ("Status", "status", "badge")],
         search=("name", "code"), filters=("faculty", "status"), select_related=("faculty", "head")),
    Crud("program", AcademicProgram, ProgramForm, "Academic Programs", "Program", app="institutions", manage_roles=ADMIN, view_roles=READ,
         columns=[("Code", "code"), ("Program", "name"), ("Degree", "degree_type"), ("Department", "department"),
                  ("Credits", "total_credit_requirement"), ("Status", "status", "badge")],
         search=("name", "code"), filters=("degree_type", "department", "status"), select_related=("department",)),
    Crud("year", AcademicYear, AcademicYearForm, "Academic Years", "Academic year", app="institutions", manage_roles=ADMIN, view_roles=READ,
         columns=[("Name", "name"), ("Start", "start_date"), ("End", "end_date"), ("Status", "status", "badge")],
         filters=("status",)),
    Crud("semester", Semester, SemesterForm, "Semesters", "Semester", app="institutions", manage_roles=ADMIN, view_roles=READ,
         columns=[("Semester", "name"), ("Year", "academic_year"), ("Start", "start_date"), ("End", "end_date"),
                  ("Registration opens", "registration_start"), ("Registration closes", "registration_end"),
                  ("Status", "status", "badge")], filters=("academic_year", "status"), select_related=("academic_year",)),
]


@login_required
def profile(request):
    require_roles(request.user, R.UNI_ADMIN, R.SUPER_ADMIN)
    obj = InstitutionProfile.get()
    old = audit.snapshot(obj)
    form = ProfileForm(request.POST or None, instance=obj)
    if request.method == "POST" and form.is_valid():
        saved = form.save()
        audit.log("institution.update", saved, old=old, new=audit.snapshot(saved))
        messages.success(request, "Institution settings saved.")
        return redirect("institutions:profile")
    return render(request, "institutions/profile.html", {"form": form})


app_name = "institutions"
urlpatterns = [path("profile/", profile, name="profile")]
for _c in CRUDS:
    urlpatterns += crud_urls(_c)
urlpatterns += [path("", lambda r: redirect("institutions:faculty_list"), name="home")]
