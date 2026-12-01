from django.conf import settings
from django.db import models


class Club(models.Model):
    """A club on Connectrs. Clubs don't sign in. Ambassadors (managers) are verified
    students who run the club. Anyone can join, or join by request, depending on
    the join policy."""

    PENDING = "PENDING"
    ACTIVE = "ACTIVE"
    STATUS_CHOICES = [
        (PENDING, "Pending approval"),
        (ACTIVE, "Active"),
    ]

    OPEN = "OPEN"
    REQUEST = "REQUEST"
    JOIN_CHOICES = [
        (OPEN, "Anyone can join"),
        (REQUEST, "Students request to join"),
    ]

    name = models.CharField(max_length=100, unique=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=ACTIVE)
    join_policy = models.CharField(max_length=20, choices=JOIN_CHOICES, default=REQUEST)

    # Shown on the club page. Only ambassadors can change these. The photo is
    # private and only served to signed-in students.
    bio = models.TextField(blank=True, default="")
    photo = models.ImageField(upload_to="club_photos/", blank=True, null=True)

    # Ambassadors: the students who manage the club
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


class ClubMembership(models.Model):
    """A student's place in a club. Ambassadors are managers, not members,
    unless they also join."""

    MEMBER = "MEMBER"
    REQUESTED = "REQUESTED"
    STATUS_CHOICES = [
        (MEMBER, "Member"),
        (REQUESTED, "Requested to join"),
    ]

    club = models.ForeignKey(Club, on_delete=models.CASCADE, related_name="memberships")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="club_memberships",
    )
    status = models.CharField(max_length=20, choices=STATUS_CHOICES)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["club", "user"], name="unique_membership_per_club"),
        ]
        ordering = ["created_at", "id"]

    def __str__(self):
        return f"{self.user} in {self.club} ({self.get_status_display()})"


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

    # The club created with this request. Pending until approved, deleted if denied.
    club = models.OneToOneField(
        Club,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="request",
    )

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


class ClubInvite(models.Model):
    # An ambassador invites a BC student to co-run an active club.
    # Accepting makes them an ambassador; declining or accepting removes the invite.
    club = models.ForeignKey(Club, on_delete=models.CASCADE, related_name="invites")
    invited_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="club_invites",
    )
    invited_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="sent_club_invites",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["club", "invited_user"], name="unique_club_invite"),
        ]

    def __str__(self):
        return f"Invite: {self.invited_user} to {self.club}"
