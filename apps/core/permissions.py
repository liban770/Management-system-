"""Backend permission enforcement helpers. The UI hides actions, but every view MUST use these."""
from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.core.exceptions import PermissionDenied


class RolesRequiredMixin(LoginRequiredMixin, UserPassesTestMixin):
    """Class-based views: set `allowed_roles` (tuple of role codes) or override get_allowed_roles()."""
    allowed_roles = ()
    raise_exception = False

    def get_allowed_roles(self):
        return self.allowed_roles

    def test_func(self):
        return self.request.user.has_role(*self.get_allowed_roles())

    def handle_no_permission(self):
        if self.request.user.is_authenticated:
            raise PermissionDenied
        return super().handle_no_permission()


def require_roles(user, *codes):
    """Function-view guard."""
    if not user.is_authenticated or not user.has_role(*codes):
        raise PermissionDenied
