from django.conf import settings
from django.db import models


class Room(models.Model):
    name = models.CharField(max_length=60)
    building = models.CharField(max_length=80, blank=True)
    campus = models.CharField(max_length=80, default="Main Campus")
    capacity = models.PositiveSmallIntegerField(default=40)
    status = models.CharField(max_length=10, default="active", choices=[("active", "Active"), ("inactive", "Inactive")])

    class Meta:
        ordering = ["building", "name"]
        constraints = [models.UniqueConstraint(fields=["campus", "building", "name"], name="uniq_room")]

    def __str__(self):
        return f"{self.building} {self.name}".strip()


class ClassSession(models.Model):
    """Recurring weekly meeting of a course offering."""

    DAYS = [(0, "Monday"), (1, "Tuesday"), (2, "Wednesday"), (3, "Thursday"), (4, "Friday"), (5, "Saturday"), (6, "Sunday")]

    offering = models.ForeignKey("academics.CourseOffering", on_delete=models.CASCADE, related_name="sessions")
    day_of_week = models.PositiveSmallIntegerField(choices=DAYS)
    start_time = models.TimeField()
    end_time = models.TimeField()
    room = models.ForeignKey(Room, on_delete=models.PROTECT, related_name="sessions")
    effective_from = models.DateField(null=True, blank=True)
    effective_until = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ["day_of_week", "start_time"]
        constraints = [models.CheckConstraint(condition=models.Q(end_time__gt=models.F("start_time")), name="session_end_after_start")]

    def __str__(self):
        return f"{self.offering.course.code} {self.get_day_of_week_display()} {self.start_time:%H:%M}-{self.end_time:%H:%M}"


class TimetableChange(models.Model):
    session = models.ForeignKey(ClassSession, null=True, on_delete=models.SET_NULL, related_name="changes")
    offering = models.ForeignKey("academics.CourseOffering", on_delete=models.CASCADE, related_name="timetable_changes")
    description = models.CharField(max_length=300)
    changed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    changed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-changed_at"]
