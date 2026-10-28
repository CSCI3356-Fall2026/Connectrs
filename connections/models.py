from django.conf import settings
from django.db import models
from django.db.models import F, Q
from django.utils import timezone


class ConnectionRequest(models.Model):

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        ACCEPTED = "accepted", "Accepted"
        DECLINED = "declined", "Declined"

    from_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="connection_requests_sent",
    )
    to_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="connection_requests_received",
    )

    # A request starts off as pending
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    created_at = models.DateTimeField(default=timezone.now)
    responded_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["from_user", "to_user"], name="unique_connection_request"),
            models.CheckConstraint(condition=~Q(from_user=F("to_user")), name="no_self_connection"),
        ]

    def __str__(self):
        return f"{self.from_user} -> {self.to_user} ({self.status})"

    # Finds requests between 2 users, regarless of direction 
    @classmethod
    def between(cls, a, b):
        return cls.objects.filter(Q(from_user=a, to_user=b) | Q(from_user=b, to_user=a))

    @classmethod
    def are_connected(cls, a, b):
        return cls.between(a, b).filter(status=cls.Status.ACCEPTED).exists()

    def other_user(self, user):
        return self.to_user if self.from_user_id == user.id else self.from_user

class Message(models.Model):

    sender = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="messages_sent",
    )
    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="messages_received",
    )
    body = models.TextField(max_length=2000)
    created_at = models.DateTimeField(default=timezone.now)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["created_at"]

    def __str__(self):
        return f"{self.sender} -> {self.recipient}: {self.body[:40]}"

    @classmethod
    def between(cls, a, b):
        return cls.objects.filter(Q(sender=a, recipient=b) | Q(sender=b, recipient=a))
