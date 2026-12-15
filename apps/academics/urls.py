from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import path

from apps.accounts import roles as R
from apps.accounts.scopes import scoped_department_ids
from apps.audit import services as audit
from apps.core.crud import Crud, crud_urls
from apps.core.permissions import require_roles

from .forms import CourseForm, CurriculumCourseForm, CurriculumForm, OfferingForm
from .models import Course, CourseOffering, Curriculum, CurriculumCourse

MANAGE = (R.UNI_ADMIN, R.REGISTRAR, R.HOD)
VIEW = (R.UNI_ADMIN, R.REGISTRAR, R.DEAN, R.HOD, R.LECTURER)


def _dept_scoped(field):
    def fn(request):
        u = request.user
        ids = scoped_department_ids(u)  # None => institution-wide
        is_course = field == "course"
        base = Course.objects.all() if is_course else CourseOffering.objects.all()
        if ids is None:
            return base
        q = Q(**{("department_id__in" if is_course else "course__department_id__in"): ids})
        if u.has_role(R.LECTURER):
            q |= Q(offerings__lecturer=u) if is_course else Q(lecturer=u)
        return base.filter(q).distinct()
    return fn


CRUDS = [
    Crud("course", Course, CourseForm, "Courses", "Course", app="academics", manage_roles=MANAGE, view_roles=VIEW,
         columns=[("Code", "code"), ("Title", "title"), ("Department", "department"), ("Credits", "credit_hours"),
                  ("Level", "level"), ("Type", "course_type"), ("Status", "status", "badge")],
         search=("code", "title"), filters=("department", "course_type", "status"), select_related=("department",),
         queryset=_dept_scoped("course")),
    Crud("offering", CourseOffering, OfferingForm, "Course Offerings", "Offering", app="academics", manage_roles=MANAGE, view_roles=VIEW,
         columns=[("Course", "course"), ("Semester", "semester"), ("Group", "class_group"), ("Lecturer", "lecturer"),
                  ("Capacity", "capacity"),
                  ("Registered", lambda o: o.registrations.filter(status__in=["pending", "registered"]).count()),
                  ("Status", "status", "badge")],
         search=("course__code", "course__title"), filters=("semester", "status"), select_related=("course", "semester", "lecturer"),
         queryset=_dept_scoped("offering")),
    Crud("curriculum", Curriculum, CurriculumForm, "Curricula", "Curriculum", app="academics", manage_roles=MANAGE, view_roles=VIEW,
         columns=[("Program", "program"), ("Version", "version"), ("Cohort from", "effective_for_cohort"),
                  ("Students pinned", lambda o: o.students.count()), ("Status", "status", "badge")],
         filters=("program", "status"), select_related=("program", "effective_for_cohort")),
]


@login_required
def curriculum_detail(request, pk):
    require_roles(request.user, *VIEW)
    cur = get_object_or_404(Curriculum.objects.select_related("program"), pk=pk)
    can_manage = request.user.has_role(*MANAGE)
    form = CurriculumCourseForm(request.POST or None)
    pinned = cur.students.count()
    editable = cur.status == Curriculum.Status.DRAFT or pinned == 0
    if request.method == "POST":
        require_roles(request.user, *MANAGE)
        if not editable:
            messages.error(request, "This curriculum is in use by enrolled students. Create a new version instead of changing it.")
        elif form.is_valid():
            cc = form.save(commit=False)
            cc.curriculum = cur
            if CurriculumCourse.objects.filter(curriculum=cur, course=cc.course).exists():
                messages.error(request, "Course already in this curriculum.")
            else:
                cc.save()
                audit.log("curriculum.add_course", cur, new={"course": cc.course.code, "semester": cc.recommended_semester})
                messages.success(request, "Course added.")
                return redirect("academics:curriculum_detail", pk=pk)
    items = cur.courses.select_related("course__department")
    return render(request, "academics/curriculum_detail.html", {
        "cur": cur, "items": items, "form": form, "can_manage": can_manage, "editable": editable, "pinned": pinned,
        "total": sum(i.course.credit_hours for i in items if i.required),
    })


@login_required
def curriculum_remove(request, pk):
    require_roles(request.user, *MANAGE)
    cc = get_object_or_404(CurriculumCourse.objects.select_related("curriculum"), pk=pk)
    cur = cc.curriculum
    if request.method == "POST":
        if cur.status != Curriculum.Status.DRAFT and cur.students.exists():
            messages.error(request, "Curriculum is in use; create a new version instead.")
        else:
            audit.log("curriculum.remove_course", cur, old={"course": cc.course.code})
            cc.delete()
            messages.success(request, "Course removed.")
    return redirect("academics:curriculum_detail", pk=cur.pk)


app_name = "academics"
urlpatterns = [
    path("curriculum/<int:pk>/", curriculum_detail, name="curriculum_detail"),
    path("curriculum/item/<int:pk>/remove/", curriculum_remove, name="curriculum_remove"),
]
for _c in CRUDS:
    urlpatterns += crud_urls(_c)
urlpatterns += [path("", lambda r: redirect("academics:course_list"), name="home")]
