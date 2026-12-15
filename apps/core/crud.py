"""Generic, permission-checked, audited list/create/edit views for configuration-style models."""
from dataclasses import dataclass, field
from typing import Callable

from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import path, reverse
from django.views import View

from apps.audit import services as audit

from .permissions import RolesRequiredMixin


@dataclass
class Crud:
    slug: str                      # url + name prefix, e.g. "faculty"
    model: type
    form: type
    title: str                     # "Faculties"
    singular: str                  # "Faculty"
    columns: list                  # [(label, accessor[, "badge"])]
    app: str                       # url namespace
    manage_roles: tuple = ()
    view_roles: tuple = ()
    search: tuple = ()
    filters: tuple = ()            # model field names with choices / FKs
    select_related: tuple = ()
    queryset: Callable = None      # optional fn(request) -> queryset (scoping)
    subtitle: str = ""
    extra_actions: list = field(default_factory=list)


def _resolve(obj, accessor):
    if callable(accessor):
        return accessor(obj)
    v = obj
    for part in accessor.split("."):
        v = getattr(v, part, None)
        if v is None:
            return None
        if callable(v):
            v = v()
    return v


class ListView_(RolesRequiredMixin, View):
    cfg: Crud = None

    def get_allowed_roles(self):
        return self.cfg.view_roles or self.cfg.manage_roles

    def get(self, request):
        c = self.cfg
        qs = c.queryset(request) if c.queryset else c.model.objects.all()
        if c.select_related:
            qs = qs.select_related(*c.select_related)
        q = request.GET.get("q", "").strip()
        if q and c.search:
            cond = Q()
            for f in c.search:
                cond |= Q(**{f"{f}__icontains": q})
            qs = qs.filter(cond)
        filter_defs = []
        for fname in c.filters:
            fld = c.model._meta.get_field(fname)
            val = request.GET.get(fname, "")
            if val:
                qs = qs.filter(**{fname: val})
            if fld.choices:
                opts = list(fld.choices)
            else:
                opts = [(o.pk, str(o)) for o in fld.related_model.objects.all()[:200]]
            filter_defs.append({"name": fname, "label": fld.verbose_name.title(), "options": opts, "value": val})
        page = Paginator(qs, 20).get_page(request.GET.get("page"))
        can_manage = request.user.has_role(*c.manage_roles)
        rows = []
        for obj in page:
            cells = []
            for col in c.columns:
                label, acc = col[0], col[1]
                kind = col[2] if len(col) > 2 else "text"
                val = _resolve(obj, acc)
                display = val
                if kind == "badge":
                    raw = getattr(obj, acc, val) if isinstance(acc, str) else val
                    disp = getattr(obj, f"get_{acc}_display", None) if isinstance(acc, str) else None
                    display = disp() if disp else val
                    val = raw
                cells.append({"value": val, "display": display, "kind": kind})
            rows.append({"obj": obj, "cells": cells,
                         "edit_url": reverse(f"{c.app}:{c.slug}_edit", args=[obj.pk]) if can_manage else None})
        querystring = "&".join(f"{k}={v}" for k, v in request.GET.items() if k != "page")
        return render(request, "core/crud_list.html", {
            "cfg": c, "page": page, "rows": rows, "headers": [col[0] for col in c.columns], "q": q,
            "filters": filter_defs, "can_manage": can_manage, "querystring": querystring,
            "create_url": reverse(f"{c.app}:{c.slug}_create") if can_manage else None,
        })


class FormView_(RolesRequiredMixin, View):
    cfg: Crud = None

    def get_allowed_roles(self):
        return self.cfg.manage_roles

    def _obj(self, pk):
        if pk is None:
            return None
        qs = self.cfg.queryset(self.request) if self.cfg.queryset else self.cfg.model.objects.all()
        return get_object_or_404(qs, pk=pk)

    def get(self, request, pk=None):
        obj = self._obj(pk)
        form = self.cfg.form(instance=obj)
        form.user = request.user
        return self._render(request, form, obj)

    def post(self, request, pk=None):
        obj = self._obj(pk)
        old = audit.snapshot(obj) if obj else None
        form = self.cfg.form(request.POST, request.FILES, instance=obj)
        form.user = request.user
        if form.is_valid():
            saved = form.save()
            audit.log(f"{self.cfg.slug}.{'update' if obj else 'create'}", saved, old=old,
                      new=audit.snapshot(saved) if obj else audit.snapshot(saved))
            messages.success(request, f"{self.cfg.singular} saved.")
            return redirect(f"{self.cfg.app}:{self.cfg.slug}_list")
        return self._render(request, form, obj)

    def _render(self, request, form, obj):
        return render(request, "core/crud_form.html", {
            "cfg": self.cfg, "form": form, "object": obj,
            "back_url": reverse(f"{self.cfg.app}:{self.cfg.slug}_list"),
        })


def crud_urls(cfg: Crud):
    return [
        path(f"{cfg.slug}/", type("L", (ListView_,), {"cfg": cfg}).as_view(), name=f"{cfg.slug}_list"),
        path(f"{cfg.slug}/new/", type("C", (FormView_,), {"cfg": cfg}).as_view(), name=f"{cfg.slug}_create"),
        path(f"{cfg.slug}/<int:pk>/edit/", type("E", (FormView_,), {"cfg": cfg}).as_view(), name=f"{cfg.slug}_edit"),
    ]
