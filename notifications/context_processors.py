from .utils import unread_count


def notification_badge(request):
    """Give every page the signed-in user's unread notification count."""
    if not request.user.is_authenticated:
        return {}
    return {"unread_notifications": unread_count(request.user)}
