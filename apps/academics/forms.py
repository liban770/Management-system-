from django import forms
from django.core.exceptions import ValidationError

from apps.accounts.scopes import scoped_department_ids
from apps.core.forms import StyledForm, StyledModelForm

from .models import Course, CourseOffering, Curriculum, CurriculumCourse


def _would_cycle(course, prereq_ids):
    """True if making `prereq_ids` prerequisites of `course` creates a cycle."""
    from .models import CoursePrerequisite
    stack, seen = list(prereq_ids), set()
    while stack:
        cid = stack.pop()
        if cid == course.pk:
            return True
        if cid in seen:
            continue
        seen.add(cid)
        stack.extend(CoursePrerequisite.objects.filter(course_id=cid).values_list("prerequisite_id", flat=True))
    return False


class CourseForm(StyledModelForm):
    prereqs = forms.ModelMultipleChoiceField(queryset=Course.objects.all(), required=False, label="Prerequisites")

    class Meta:
        model = Course
        fields = ["department", "code", "title", "description", "credit_hours", "level", "course_type", "status"]

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        if self.instance.pk:
            self.fields["prereqs"].initial = list(self.instance.prerequisites.values_list("pk", flat=True))
            self.fields["prereqs"].queryset = Course.objects.exclude(pk=self.instance.pk)

    def clean_department(self):
        dept = self.cleaned_data["department"]
        user = getattr(self, "user", None)
        if user is not None:
            ids = scoped_department_ids(user)
            if ids is not None and dept.pk not in ids:
                raise ValidationError("You can only manage courses in your own department(s).")
        return dept

    def clean(self):
        data = super().clean()
        pre = data.get("prereqs")
        if pre and self.instance.pk and _would_cycle(self.instance, [p.pk for p in pre]):
            self.add_error("prereqs", "These prerequisites would create a circular dependency.")
        return data

    def save(self, commit=True):
        course = super().save(commit)
        if commit:
            from .models import CoursePrerequisite
            wanted = set(p.pk for p in self.cleaned_data.get("prereqs", []))
            CoursePrerequisite.objects.filter(course=course).exclude(prerequisite_id__in=wanted).delete()
            for pid in wanted:
                CoursePrerequisite.objects.get_or_create(course=course, prerequisite_id=pid)
        return course


class CurriculumForm(StyledModelForm):
    class Meta:
        model = Curriculum
        fields = ["program", "version", "effective_for_cohort", "status"]


class CurriculumCourseForm(StyledModelForm):
    class Meta:
        model = CurriculumCourse
        fields = ["course", "recommended_semester", "course_type", "required"]


class OfferingForm(StyledModelForm):
    class Meta:
        model = CourseOffering
        fields = ["course", "semester", "lecturer", "class_group", "capacity", "status"]

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        from apps.accounts.models import User
        from apps.accounts.roles import LECTURER
        self.fields["lecturer"].queryset = User.objects.filter(
            is_active=True, role_assignments__role__code=LECTURER, role_assignments__revoked_at__isnull=True).distinct()

    def clean_course(self):
        course = self.cleaned_data["course"]
        user = getattr(self, "user", None)
        if user is not None:
            ids = scoped_department_ids(user)
            if ids is not None and course.department_id not in ids:
                raise ValidationError("You can only offer courses from your own department(s).")
        return course
