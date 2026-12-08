from django.utils import timezone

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



def mark_messages_seen(user, sender):
    """The user has read sender's messages, so mark that message notification read too."""
    Notification.objects.filter(
        recipient=user, actor=sender, kind=Notification.Kind.MESSAGE, read_at__isnull=True,
    ).update(read_at=timezone.now())