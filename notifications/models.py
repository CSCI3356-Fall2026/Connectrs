from django.conf import settings
from django.db import models
from django.utils import timezone


class Notification(models.Model):
    """One alert for one student, like "Casey Nguyen wants to connect"."""

    class Kind(models.TextChoices):
        CONNECTION_REQUEST = "connection_request", "Connection request"
        CONNECTION_ACCEPTED = "connection_accepted", "Connection accepted"
        MESSAGE = "message", "New message"
        EVENT_UPDATED = "event_updated", "Event details changed"
        RSVP = "rsvp", "New RSVP"
        RIDE_CLAIMED = "ride_claimed", "Driver offered a ride"
        WAITLIST_PROMOTED = "waitlist_promoted", "Off the waitlist"
        LISTING_CLAIMED = "listing_claimed", "Someone wants to buy your item"
        LISTING_SOLD = "listing_sold", "Purchase confirmed"
        LISTING_RELEASED = "listing_released", "Sale fell through"

    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="notifications",
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="notifications_caused",
    )
    kind = models.CharField(max_length=30, choices=Kind.choices)
    text = models.CharField(max_length=200)
    link = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"To {self.recipient}: {self.text}"
