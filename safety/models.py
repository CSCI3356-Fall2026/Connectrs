from django.conf import settings
from django.db import models
from django.db.models import F, Q


class Block(models.Model):
    blocker = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="blocks_made",
    )
    blocked = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="blocks_received",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["blocker", "blocked"], name="unique_block"),
            models.CheckConstraint(condition=~Q(blocker=F("blocked")), name="no_self_block"),
        ]

    def __str__(self):
        return f"{self.blocker} blocked {self.blocked}"

    @classmethod
    def hidden_ids(cls, user):
        if not user.is_authenticated:
            return set()
        pairs = cls.objects.filter(Q(blocker=user) | Q(blocked=user)).values_list("blocker_id", "blocked_id")
        return {b if a == user.id else a for a, b in pairs}

    @classmethod
    def exists_between(cls, a, b):
        return cls.objects.filter(Q(blocker=a, blocked=b) | Q(blocker=b, blocked=a)).exists()


class Report(models.Model):

    HARASSMENT = "HARASSMENT"
    UNSAFE = "UNSAFE"
    SCAM = "SCAM"
    NO_SHOW = "NO_SHOW"
    FAKE = "FAKE"
    INAPPROPRIATE = "INAPPROPRIATE"
    OTHER = "OTHER"
    REASONS = [
        (HARASSMENT, "Harassment or threats"),
        (UNSAFE, "Unsafe driving or behavior on a ride"),
        (SCAM, "Scam or payment problem"),
        (NO_SHOW, "Repeated no-shows"),
        (FAKE, "Fake account or not a BC student"),
        (INAPPROPRIATE, "Inappropriate content"),
        (OTHER, "Something else"),
    ]

    OPEN = "OPEN"
    REVIEWED = "REVIEWED"
    DISMISSED = "DISMISSED"
    STATUSES = [(OPEN, "Open"), (REVIEWED, "Action taken"), (DISMISSED, "Dismissed")]

    reporter = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="reports_made",
    )
    reported = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="reports_received",
    )
    reason = models.CharField(max_length=20, choices=REASONS)
    details = models.TextField(max_length=1000, blank=True)
    status = models.CharField(max_length=20, choices=STATUSES, default=OPEN)
    created_at = models.DateTimeField(auto_now_add=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
    )

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(condition=~Q(reporter=F("reported")), name="no_self_report"),
        ]

    def __str__(self):
        return f"{self.reporter} reported {self.reported} ({self.get_reason_display()})"