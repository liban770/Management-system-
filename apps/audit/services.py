from .middleware import current_correlation_id, current_request
from .models import AuditEvent

_SKIP_FIELDS = {"password"}


def snapshot(obj):
    """Plain-dict view of a model instance's concrete fields (for old/new value capture)."""
    data = {}
    for f in obj._meta.concrete_fields:
        if f.name in _SKIP_FIELDS:
            continue
        v = getattr(obj, f.attname, None)
        data[f.name] = None if v is None else str(v)
    return data


def diff(old, new):
    keys = {k for k in set(old or {}) | set(new or {}) if (old or {}).get(k) != (new or {}).get(k)}
    return ({k: (old or {}).get(k) for k in keys}, {k: (new or {}).get(k) for k in keys})


def log(action, obj=None, *, actor=None, old=None, new=None, reason="", model_label="", object_id="", object_repr=""):
    req = current_request()
    if actor is None and req is not None:
        u = getattr(req, "user", None)
        if u is not None and u.is_authenticated:
            actor = u
    ip = None
    if req is not None:
        ip = req.META.get("REMOTE_ADDR") or None
    if obj is not None:
        model_label = model_label or obj._meta.label
        object_id = object_id or str(obj.pk)
        object_repr = object_repr or str(obj)[:255]
    if old is not None and new is not None:
        old, new = diff(old, new)
    return AuditEvent.objects.create(
        actor=actor, actor_email=(actor.email if actor else ""), action=action, model_label=model_label,
        object_id=object_id, object_repr=object_repr[:255], old_values=old, new_values=new,
        reason=reason, correlation_id=current_correlation_id(), ip_address=ip,
    )
