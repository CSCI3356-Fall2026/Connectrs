from django.contrib.auth.models import User
from django.db import models


class Event(models.Model):

    REQUEST = "REQUEST"
    RIDESHARE = "RIDESHARE"
    SOCIAL = "SOCIAL"

    EVENT_TYPES = [
        (REQUEST, "Ride Request"),
        (RIDESHARE, "Rideshare Request"),
        (SOCIAL, "Social Event"),
    ]

    # Social events only: how rides work for the event
    NO_RIDES = "NONE"
    DRIVERS_WELCOME = "OFFERS"
    RIDE_PROVIDED = "PROVIDED"

    RIDE_SETTINGS = [
        (NO_RIDES, "No rides"),
        (DRIVERS_WELCOME, "Drivers welcome: people RSVP and offer rides"),
        (RIDE_PROVIDED, "Ride provided by me"),
    ]

    title = models.CharField(max_length=100)
    description = models.TextField()
    event_type = models.CharField(max_length=20, choices=EVENT_TYPES)

    creator = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="created_events"
    )

    date = models.DateField()
    time = models.TimeField()

    # Ride requests: origin and destination are required.
    # Rideshare: origin and destination are required.
    # Social with rides: origin is the pickup point, if there is one.
    origin = models.CharField(max_length=200, blank=True)
    destination = models.CharField(max_length=200, blank=True)

    # Social events only: where the event happens
    location = models.CharField(max_length=200, blank=True)

    # Social events only
    ride_setting = models.CharField(
        max_length=20,
        choices=RIDE_SETTINGS,
        blank=True,
        default="",
    )

    # Rideshare: riders wanted. Social with ride provided: seats available.
    capacity = models.PositiveIntegerField(null=True, blank=True)

    price_per_person = models.DecimalField(
        max_digits=6,
        decimal_places=2,
        null=True,
        blank=True
    )

    created_at = models.DateTimeField(auto_now_add=True)

    @property
    def accepts_driver_offers(self):
        """True when people can RSVP and say how many seats they can drive."""
        return self.event_type == self.REQUEST or (
            self.event_type == self.SOCIAL
            and self.ride_setting == self.DRIVERS_WELCOME
        )

    @property
    def ride_label(self):
        """Short ride status for social events. Ride types don't need one."""
        if self.event_type != self.SOCIAL:
            return ""
        return dict(self.RIDE_SETTINGS).get(self.ride_setting, "")

    def __str__(self):
        return self.title


class Rsvp(models.Model):

    MAX_SEATS = 8

    event = models.ForeignKey(
        Event,
        on_delete=models.CASCADE,
        related_name="rsvps"
    )

    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="rsvps"
    )

    # 0 means going as a passenger, or not driving
    seats_offered = models.PositiveSmallIntegerField(default=0)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["event", "user"],
                name="unique_rsvp_per_user_event",
            )
        ]

    def __str__(self):
        return f"{self.user} → {self.event}"
