from django import forms
from django.conf import settings
from django.contrib.auth.forms import AuthenticationForm
from django.core.cache import cache
from django.utils import timezone

from apps.core.forms import StyledForm, StyledFormMixin

from .models import Role, User, UserRole


class ThrottledAuthenticationForm(StyledFormMixin, AuthenticationForm):
    username = forms.EmailField(label="Email", widget=forms.EmailInput(attrs={"autofocus": True, "autocomplete": "username"}))

    def clean(self):
        key = "login-fail:" + (self.data.get("username", "") or "").lower()
        if cache.get(key, 0) >= settings.LOGIN_MAX_FAILURES:
            raise forms.ValidationError("Too many failed attempts. Please try again in 15 minutes.", code="locked")
        try:
            return super().clean()
        except forms.ValidationError:
            cache.set(key, cache.get(key, 0) + 1, settings.LOGIN_LOCKOUT_SECONDS)
            raise


class UserCreateForm(StyledFormMixin, forms.ModelForm):
    password = forms.CharField(widget=forms.PasswordInput, min_length=10, required=False,
                               help_text="Leave blank to send a password-reset link instead.")

    class Meta:
        model = User
        fields = ["email", "first_name", "last_name", "password"]

    def save(self, commit=True):
        user = super().save(commit=False)
        user.email = user.email.lower()
        if self.cleaned_data.get("password"):
            user.set_password(self.cleaned_data["password"])
        else:
            user.set_unusable_password()
        if commit:
            user.save()
        return user


class AssignRoleForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = UserRole
        fields = ["role", "scope_type", "scope_id", "expires_at"]
        labels = {"scope_id": "Scope ID (faculty/department id, if scoped)", "expires_at": "Expires (temporary delegation)"}

    def clean(self):
        data = super().clean()
        if data.get("scope_type") != "global" and not data.get("scope_id"):
            self.add_error("scope_id", "A scope ID is required for scoped roles.")
        if data.get("expires_at") and data["expires_at"] <= timezone.now():
            self.add_error("expires_at", "Expiry must be in the future.")
        return data
