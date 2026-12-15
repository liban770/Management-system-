from django import template

register = template.Library()

_GOOD = {"active", "enrolled", "approved", "registered", "accepted", "published", "present", "open", "open_registration",
         "verified", "eligible", "ok", "open_reg"}
_WARN = {"pending", "submitted", "under_review", "planned", "draft", "late", "waitlisted", "on_leave", "info_required", "examination"}
_BAD = {"suspended", "rejected", "absent", "expelled", "withdrawn", "dropped", "cancelled", "failed", "hold"}
_INFO = {"excused", "completed", "graduated"}


@register.filter
def badge_class(value):
    v = str(value).lower()
    if v in _GOOD:
        return "badge-success"
    if v in _WARN:
        return "badge-warn"
    if v in _BAD:
        return "badge-danger"
    if v in _INFO:
        return "badge-info"
    return "badge-muted"


@register.filter
def get_item(d, key):
    try:
        return d.get(key)
    except AttributeError:
        return None


@register.filter
def pct(value):
    try:
        return f"{float(value):.1f}%"
    except (TypeError, ValueError):
        return "—"


@register.simple_tag
def field_row(field):
    return field
