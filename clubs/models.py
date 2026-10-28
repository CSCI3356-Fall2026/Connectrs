from django.conf import settings
from django.db import models


class Club(models.Model):
    """A club on Connectrs. Clubs don't sign in. Verified students manage them
    and can post events as the club."""

    name = models.CharField(max_length=100, unique=True)
    managers = models.ManyToManyField(
        settings.AUTH_USER_MODEL,
        related_name="managed_clubs",
        blank=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class ClubRequest(models.Model):

    PENDING = "PENDING"
    APPROVED = "APPROVED"
    DENIED = "DENIED"

    STATUS_CHOICES = [
        (PENDING, "Pending"),
        (APPROVED, "Approved"),
        (DENIED, "Denied"),
    ]

    requester = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="club_requests",
    )

    club_name = models.CharField(max_length=100)
    explanation = models.TextField(blank=True, max_length=1000)

    # Private. Only admins can download it, and it's deleted after a decision.
    document = models.FileField(upload_to="club_requests/%Y/%m/", blank=True, null=True)

    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=PENDING)
    created_at = models.DateTimeField(auto_now_add=True)
    decided_at = models.DateTimeField(null=True, blank=True)
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="decided_club_requests",
    )

    def __str__(self):
        return f"{self.club_name} ({self.get_status_display()})"
