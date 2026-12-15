from django.contrib import messages
from django.contrib.auth import views as auth_views
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from apps.audit import services as audit
from apps.core.permissions import require_roles
from django.contrib.auth.decorators import login_required

from . import roles as R
from .forms import AssignRoleForm, ThrottledAuthenticationForm, UserCreateForm
from .models import Role, User, UserRole

ADMINS = (R.SUPER_ADMIN, R.UNI_ADMIN)


class LoginView(auth_views.LoginView):
    template_name = "authentication/login.html"
    authentication_form = ThrottledAuthenticationForm
    redirect_authenticated_user = True


@login_required
def user_list(request):
    require_roles(request.user, *ADMINS)
    qs = User.objects.all().prefetch_related("role_assignments__role")
    q = request.GET.get("q", "").strip()
    if q:
        qs = qs.filter(Q(email__icontains=q) | Q(first_name__icontains=q) | Q(last_name__icontains=q))
    page = Paginator(qs, 25).get_page(request.GET.get("page"))
    return render(request, "accounts/user_list.html", {"page": page, "q": q})


@login_required
def user_create(request):
    require_roles(request.user, *ADMINS)
    form = UserCreateForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        audit.log("user.create", user, new=audit.snapshot(user))
        messages.success(request, "Account created. Assign a role to grant access.")
        return redirect("accounts:user_detail", pk=user.pk)
    return render(request, "core/crud_form.html", {"form": form, "cfg": type("c", (), {"singular": "User account", "title": "Users"}),
                                                    "object": None, "back_url": "/accounts/users/"})


@login_required
def user_detail(request, pk):
    require_roles(request.user, *ADMINS)
    target = get_object_or_404(User, pk=pk)
    form = AssignRoleForm(request.POST or None)
    if request.method == "POST" and "assign" in request.POST:
        if form.is_valid():
            # Only a Super Administrator can mint other administrators.
            role = form.cleaned_data["role"]
            if role.code in (R.SUPER_ADMIN, R.UNI_ADMIN) and not request.user.has_role(R.SUPER_ADMIN):
                messages.error(request, "Only a Super Administrator can assign administrator roles.")
            else:
                ur = form.save(commit=False)
                ur.user, ur.assigned_by = target, request.user
                ur.save()
                audit.log("role.assign", ur, new={"user": target.email, "role": role.code, "scope": f"{ur.scope_type}:{ur.scope_id}"})
                messages.success(request, "Role assigned.")
                return redirect("accounts:user_detail", pk=pk)
    return render(request, "accounts/user_detail.html", {
        "target": target, "form": form,
        "assignments": target.role_assignments.select_related("role"),
    })


@login_required
def revoke_role(request, pk):
    require_roles(request.user, *ADMINS)
    ur = get_object_or_404(UserRole, pk=pk)
    if request.method == "POST" and not ur.revoked_at:
        ur.revoked_at = timezone.now()
        ur.save(update_fields=["revoked_at"])
        audit.log("role.revoke", ur, new={"user": ur.user.email, "role": ur.role.code})
        messages.success(request, "Role revoked.")
    return redirect("accounts:user_detail", pk=ur.user_id)


@login_required
def toggle_active(request, pk):
    require_roles(request.user, *ADMINS)
    target = get_object_or_404(User, pk=pk)
    if request.method == "POST":
        if target == request.user:
            messages.error(request, "You cannot deactivate your own account.")
        else:
            target.is_active = not target.is_active
            target.save(update_fields=["is_active"])
            if not target.is_active:  # revoke active sessions
                from django.contrib.sessions.models import Session
                for s in Session.objects.all():
                    if s.get_decoded().get("_auth_user_id") == str(target.pk):
                        s.delete()
            audit.log("user.activate" if target.is_active else "user.deactivate", target)
            messages.success(request, "Account status updated.")
    return redirect("accounts:user_detail", pk=pk)


@login_required
def permission_matrix(request):
    require_roles(request.user, *ADMINS)
    from apps.core.navigation import NAV
    items = [it for sec in NAV for it in sec["items"]]
    matrix = []
    for code, name, desc in R.ROLE_CATALOGUE:
        matrix.append({"code": code, "name": name, "desc": desc,
                       "cells": [(it["roles"] is None or code in it["roles"]) for it in items]})
    return render(request, "accounts/matrix.html", {"items": items, "matrix": matrix})
