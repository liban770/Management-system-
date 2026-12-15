from django.contrib.auth import get_user_model
from django.core.mail import send_mail
from django.urls import reverse

from .models import Notification


def notify(user, title, body="", url="", dedupe_key="", email=False):
    """Create an in-app notification (idempotent when dedupe_key is given). Never include sensitive data in titles."""
    if dedupe_key and Notification.objects.filter(user=user, dedupe_key=dedupe_key).exists():
        return None
    n = Notification.objects.create(user=user, title=title[:160], body=body[:400], url=url, dedupe_key=dedupe_key)
    if email and user.email:
        try:
            send_mail(title, body or title, None, [user.email], fail_silently=True)
        except Exception:  # notifications must never break a business transaction (BR-016)
            pass
    return n
