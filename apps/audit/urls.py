from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import render
from django.urls import path

from apps.accounts import roles as R
from apps.core.permissions import require_roles

from .models import AuditEvent


@login_required
def audit_list(request):
    require_roles(request.user, R.SUPER_ADMIN, R.UNI_ADMIN)
    qs = AuditEvent.objects.all()
    q = request.GET.get("q", "").strip()
    action = request.GET.get("action", "").strip()
    if q:
        qs = qs.filter(Q(actor_email__icontains=q) | Q(object_repr__icontains=q) | Q(model_label__icontains=q) | Q(object_id=q))
    if action:
        qs = qs.filter(action__startswith=action)
    page = Paginator(qs, 30).get_page(request.GET.get("page"))
    actions = sorted({a.split(".")[0] for a in AuditEvent.objects.values_list("action", flat=True).distinct()})
    return render(request, "audit/list.html", {"page": page, "q": q, "action": action, "actions": actions})


app_name = "audit"
urlpatterns = [path("", audit_list, name="list")]
