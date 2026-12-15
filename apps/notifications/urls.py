from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import path
from django.utils import timezone

from .models import Notification


@login_required
def notification_list(request):
    return render(request, "notifications/list.html", {"items": request.user.notifications.all()[:100]})


@login_required
def mark_read(request, pk=None):
    if request.method == "POST":
        qs = request.user.notifications.filter(read_at__isnull=True)
        if pk:
            qs = qs.filter(pk=pk)
        qs.update(read_at=timezone.now())
    return redirect("notifications:list")


app_name = "notifications"
urlpatterns = [
    path("", notification_list, name="list"),
    path("read/", mark_read, name="read_all"),
    path("read/<int:pk>/", mark_read, name="read"),
]
