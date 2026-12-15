def unread(request):
    if not request.user.is_authenticated:
        return {}
    qs = request.user.notifications.filter(read_at__isnull=True)
    return {"unread_count": qs.count(), "recent_notifications": list(qs[:5])}
