"""Creates notifications when things happen elsewhere on the site.

Signals let this app react when another app saves something, without
changing any code in that app. Django calls these functions automatically:
  pre_save  runs just BEFORE a row is saved (we remember its old status)
  post_save runs just AFTER a row is saved (we decide whether to notify)
  post_delete runs just AFTER a row is deleted (we remove alerts about it)
"""
from django.db.models.signals import post_delete, post_save, pre_save
from django.dispatch import receiver
from django.urls import reverse

from connections.models import ConnectionRequest, Message
from events.models import Event, Rsvp

from .models import Notification
from .utils import display_name, notify

Kind = Notification.Kind


def remember_old_status(sender, instance, **kwargs):
    """Save the status the row had in the database before this save."""
    if instance.pk:
        instance._old_status = (
            sender.objects.filter(pk=instance.pk).values_list("status", flat=True).first()
        )
    else:
        instance._old_status = None


pre_save.connect(remember_old_status, sender=ConnectionRequest)
pre_save.connect(remember_old_status, sender=Rsvp)


# ---------- Connections ----------

@receiver(post_save, sender=ConnectionRequest)
def connection_changed(sender, instance, created, **kwargs):
    req = instance
    old = getattr(req, "_old_status", None)
    Status = ConnectionRequest.Status

    # A new request (or one that was declined and sent again)
    if req.status == Status.PENDING and (created or old != Status.PENDING):
        notify(
            req.to_user, Kind.CONNECTION_REQUEST,
            f"{display_name(req.from_user)} wants to connect",
            link=reverse("connections") + "?tab=received",
            actor=req.from_user,
        )

    # The request just got accepted: tell the person who sent it
    elif req.status == Status.ACCEPTED and old != Status.ACCEPTED:
        notify(
            req.from_user, Kind.CONNECTION_ACCEPTED,
            f"{display_name(req.to_user)} accepted your connection request",
            link=reverse("thread", args=[req.to_user_id]),
            actor=req.to_user,
        )


# ---------- Messages ----------

@receiver(post_save, sender=Message)
def message_sent(sender, instance, created, **kwargs):
    msg = instance
    if not created or msg.read_at is not None:
        return
    # One unread alert per person is enough. Five texts shouldn't mean five alerts.
    already = Notification.objects.filter(
        recipient=msg.recipient, actor=msg.sender, kind=Kind.MESSAGE, read_at__isnull=True
    ).exists()
    if not already:
        notify(
            msg.recipient, Kind.MESSAGE,
            f"{display_name(msg.sender)} sent you a message",
            link=reverse("thread", args=[msg.sender_id]),
            actor=msg.sender,
        )


# ---------- Event RSVPs and the waitlist ----------

def rsvp_text(rsvp):
    """What to tell the event's creator, worded for each event type."""
    who, event = display_name(rsvp.user), rsvp.event
    if rsvp.status == Rsvp.WAITLIST:
        return Kind.RSVP, f"{who} joined the waitlist for {event.title}"
    if event.event_type == Event.REQUEST:
        if rsvp.seats_offered > 0:
            return Kind.RIDE_CLAIMED, f"{who} offered to drive for {event.title}"
        return Kind.RSVP, f"{who} is riding along on {event.title}"
    if event.event_type == Event.RIDESHARE:
        return Kind.RSVP, f"{who} joined your rideshare: {event.title}"
    if rsvp.seats_offered > 0:
        return Kind.RSVP, f"{who} is going to {event.title} and can drive"
    return Kind.RSVP, f"{who} is going to {event.title}"


@receiver(post_save, sender=Rsvp)
def rsvp_saved(sender, instance, created, **kwargs):
    rsvp = instance
    old = getattr(rsvp, "_old_status", None)
    link = reverse("event_detail", args=[rsvp.event_id])

    # Someone new RSVP'd: tell whoever posted the event
    if created:
        kind, text = rsvp_text(rsvp)
        notify(rsvp.event.creator, kind, text, link=link, actor=rsvp.user)

    # Moved from the waitlist to going: tell that person
    elif old == Rsvp.WAITLIST and rsvp.status == Rsvp.GOING:
        notify(
            rsvp.user, Kind.WAITLIST_PROMOTED,
            f"A spot opened up. You're going to {rsvp.event.title}",
            link=link,
        )


# ---------- Clean up when something is deleted ----------
# If a request is cancelled or an RSVP is removed, the alert about it would point
# at something that no longer exists, so take it away too. This also stops
# duplicates when the demo commands delete and recreate their sample data.

@receiver(post_delete, sender=ConnectionRequest)
def connection_deleted(sender, instance, **kwargs):
    Notification.objects.filter(
        recipient_id=instance.to_user_id, actor_id=instance.from_user_id,
        kind=Kind.CONNECTION_REQUEST,
    ).delete()
    Notification.objects.filter(
        recipient_id=instance.from_user_id, actor_id=instance.to_user_id,
        kind=Kind.CONNECTION_ACCEPTED,
    ).delete()


@receiver(post_delete, sender=Message)
def message_deleted(sender, instance, **kwargs):
    # Only remove the alert once none of that person's unread messages are left
    still_unread = Message.objects.filter(
        sender_id=instance.sender_id, recipient_id=instance.recipient_id, read_at__isnull=True
    ).exists()
    if not still_unread:
        Notification.objects.filter(
            recipient_id=instance.recipient_id, actor_id=instance.sender_id, kind=Kind.MESSAGE,
        ).delete()


@receiver(post_delete, sender=Rsvp)
def rsvp_deleted(sender, instance, **kwargs):
    link = reverse("event_detail", args=[instance.event_id])
    # The creator's "X is going" alert, and this person's "a spot opened up" alert
    Notification.objects.filter(
        actor_id=instance.user_id, link=link,
        kind__in=[Kind.RSVP, Kind.RIDE_CLAIMED],
    ).delete()
    Notification.objects.filter(
        recipient_id=instance.user_id, link=link, kind=Kind.WAITLIST_PROMOTED,
    ).delete()
