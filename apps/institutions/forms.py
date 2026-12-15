from apps.core.forms import StyledModelForm

from .models import AcademicProgram, AcademicYear, Department, Faculty, InstitutionProfile, Semester


class FacultyForm(StyledModelForm):
    class Meta:
        model = Faculty
        fields = ["name", "code", "description", "dean", "status"]


class DepartmentForm(StyledModelForm):
    class Meta:
        model = Department
        fields = ["faculty", "name", "code", "head", "status"]


class ProgramForm(StyledModelForm):
    class Meta:
        model = AcademicProgram
        fields = ["department", "name", "code", "degree_type", "duration_semesters", "total_credit_requirement",
                  "entry_requirements", "graduation_requirements", "status"]


class AcademicYearForm(StyledModelForm):
    class Meta:
        model = AcademicYear
        fields = ["name", "start_date", "end_date", "status"]


class SemesterForm(StyledModelForm):
    class Meta:
        model = Semester
        fields = ["academic_year", "name", "start_date", "end_date", "registration_start", "registration_end",
                  "grade_deadline", "status"]


class ProfileForm(StyledModelForm):
    class Meta:
        model = InstitutionProfile
        exclude = []
