from .models import Notification


def display_name(user):
    return user.get_full_name() or user.username


def notify(recipient, kind, text, link="", actor=None):
    """Create one notification. Never notifies people about their own actions."""
    if actor is not None and actor == recipient:
        return None
    return Notification.objects.create(
        recipient=recipient, actor=actor, kind=kind, text=text, link=link
    )


def unread_count(user):
    return Notification.objects.filter(recipient=user, read_at__isnull=True).count()
