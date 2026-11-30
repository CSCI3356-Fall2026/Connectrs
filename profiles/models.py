from django.conf import settings
from django.core.validators import MinValueValidator, MaxValueValidator
from django.db import models


class Interest(models.Model):
    """A toggleable tag shown on the profile. One table backs every tag group
    (interests, music vibe, conversation level); `category` keeps them apart."""

    INTEREST = "INTEREST"
    MUSIC = "MUSIC"
    CONVERSATION = "CONVERSATION"

    CATEGORIES = [
        (INTEREST, "Interests"),
        (MUSIC, "Music Vibe"),
        (CONVERSATION, "Conversation Level"),
    ]

    # Stored lowercase so "Hiking" and "hiking" are the same tag. Shown title-cased.
    name = models.CharField(max_length=40)
    category = models.CharField(max_length=20, choices=CATEGORIES, default=INTEREST)

    class Meta:
        ordering = ["category", "name"]
        constraints = [
            models.UniqueConstraint(fields=["category", "name"], name="unique_tag_per_category"),
        ]

    def __str__(self):
        return self.label

    @property
    def label(self):
        """Human-friendly display of the canonical lowercase name."""
        return self.name.title()

    @property
    def color_index(self):
        """Stable 0-5 bucket so each tag keeps the same pill color across pages."""
        return sum(ord(c) for c in self.name) % 6


class Profile(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    class_year = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1900), MaxValueValidator(2100)]
    )
    major = models.CharField(max_length=100)
    second_major = models.CharField(max_length=100, blank=True)
    bio = models.TextField(max_length=500, blank=True)
    photo = models.ImageField(upload_to="profile_photos/", blank=True)

    # Toggleable tags, grouped by category on the Interest model.
    interests = models.ManyToManyField(Interest, blank=True, related_name="profiles")

    # Payment handles, shown only to people on the same ride. Stored without the @ or $.
    venmo_username = models.CharField(max_length=30, blank=True)
    cashapp_tag = models.CharField(max_length=21, blank=True)
    # Simple on/off preferences.
    push_notifications = models.BooleanField(default=False)
    luggage_space_required = models.BooleanField(default=False)

    # Conversation level: a single 1-5 setting (Quiet .. Talkative). 0 = not set.
    CONVERSATION_UNSET = 0
    CONVERSATION_LEVELS = [
        (CONVERSATION_UNSET, "Not set"),
        (1, "Quiet"),
        (2, "Mostly quiet"),
        (3, "In between"),
        (4, "Chatty"),
        (5, "Talkative"),
    ]
    conversation_level = models.PositiveSmallIntegerField(
        choices=CONVERSATION_LEVELS, default=CONVERSATION_UNSET
    )

    def tags_in(self, category):
        """Selected tags for one category, for rendering on the profile."""
        return self.interests.filter(category=category)

    # Zero-argument accessors so templates can render each group directly.
    @property
    def interest_tags(self):
        return self.tags_in(Interest.INTEREST)

    @property
    def music_tag(self):
        """Music vibe is exclusive, so return the single selected tag or None."""
        return self.tags_in(Interest.MUSIC).first()

    @property
    def conversation_label(self):
        """Human-friendly label for the current conversation level."""
        return dict(self.CONVERSATION_LEVELS).get(self.conversation_level, "")
