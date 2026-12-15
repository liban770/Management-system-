from django.apps import AppConfig


class AccountsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.accounts"

    def ready(self):
        from django.contrib.auth.signals import user_logged_in, user_login_failed
        from django.dispatch import receiver

        from apps.audit import services as audit

        @receiver(user_logged_in)
        def _on_login(sender, request, user, **kw):
            audit.log("auth.login", user, actor=user)

        @receiver(user_login_failed)
        def _on_fail(sender, credentials, request=None, **kw):
            audit.log("auth.login_failed", model_label="accounts.User", object_repr=str(credentials.get("username", ""))[:255])
