from django.contrib.auth.models import User
from django.db import models


class Tag(models.Model):

    name = models.CharField(max_length=24, unique=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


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

    # Set when the creator posts as a club they manage. Blank = posted as the creator.
    club = models.ForeignKey(
        "clubs.Club",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="events",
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

    # Max people going. Anyone past this goes on the waitlist. Blank = no limit.
    capacity = models.PositiveIntegerField(null=True, blank=True)

    price_per_person = models.DecimalField(
        max_digits=6,
        decimal_places=2,
        null=True,
        blank=True
    )

    tags = models.ManyToManyField(Tag, related_name="events", blank=True)

    # Optional photo for any event type. Stored in the private media folder and
    # only served to signed-in students through events/<id>/photo/.
    photo = models.FileField(upload_to="event_photos/%Y/%m/", blank=True, null=True)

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

    @property
    def is_full(self):
        """True when the capacity is reached. Events with no capacity are never full.
        Uses the going count from the view if there is one, so lists don't run extra queries."""
        if self.capacity is None:
            return False
        going = getattr(self, "going", None)
        if going is None:
            going = sum(1 for r in self.rsvps.all() if r.status == Rsvp.GOING)
        return going >= self.capacity

    @property
    def claimed_by(self):
        """Ride requests only: the user who claimed the ride. A driver claims it by going
        with at least one seat. The earliest such driver is returned. None otherwise."""
        if self.event_type != self.REQUEST:
            return None
        drivers = [r for r in self.rsvps.all() if r.status == Rsvp.GOING and r.seats_offered > 0]
        if not drivers:
            return None
        return min(drivers, key=lambda r: (r.created_at, r.id)).user

    @property
    def has_payments(self):
        """Rides with a price can be paid for. Plain social events can't."""
        if not self.price_per_person:
            return False
        return self.event_type in (self.REQUEST, self.RIDESHARE) or self.ride_setting in (
            self.DRIVERS_WELCOME, self.RIDE_PROVIDED)

    @property
    def payee(self):
        """Who gets paid. A BC student offering a ride (the earliest going driver) is paid
        directly. With no driver it is an outside ride such as an Uber, so the creator is paid."""
        drivers = [r for r in self.rsvps.all() if r.status == Rsvp.GOING and r.seats_offered > 0]
        if drivers:
            return min(drivers, key=lambda r: (r.created_at, r.id)).user
        return self.creator

    def has_room(self):
        """True if one more person can go without waitlisting. Reads the database,
        so call it inside a transaction that locks the event row."""
        if self.capacity is None:
            return True
        going = self.rsvps.filter(status=Rsvp.GOING).count()
        return going < self.capacity

    def __str__(self):
        return self.title


class Rsvp(models.Model):

    GOING = "GOING"
    WAITLIST = "WAITLIST"

    STATUS_CHOICES = [
        (GOING, "Going"),
        (WAITLIST, "Waitlist"),
    ]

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

    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=GOING)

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


class Payment(models.Model):
    """A rider's share of a ride, marked as paid. Payments happen in Venmo or Cash App,
    so this is a self-reported record: the rider or the person being paid can set it."""
    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="payments")
    payer = models.ForeignKey(User, on_delete=models.CASCADE, related_name="payments_made")
    marked_by = models.ForeignKey(User, on_delete=models.CASCADE, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["event", "payer"], name="one_payment_per_rider"),
        ]

    def __str__(self):
        return f"{self.payer} paid for {self.event}"


class EventMessage(models.Model):
    read_by = models.ManyToManyField(User, related_name="+", blank=True)
    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="chat_messages")
    author = models.ForeignKey(User, on_delete=models.CASCADE)
    body = models.TextField(max_length=2000)
    created_at = models.DateTimeField(auto_now_add=True)
