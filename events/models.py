from django.db import models
from django.contrib.auth.models import User

# Create your models here.
class Event(models.Model):

    EVENT_TYPES = [
        ("GROUP" , "Group Event"),
        ('REQUEST', 'Ride Request'),
        ('DRIVER', 'Driver Offering'),
    ]

    title = models.CharField(max_length=100)
    description = models.TextField()
    event_type = models.CharField(max_length=20, choices=EVENT_TYPES)
    description = models.TextField()

    creator = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="created_events"
    )

    date = models.DateField()

    time = models.TimeField()

    origin = models.CharField(max_length=200)

    destination = models.CharField(max_length=200)

    created_at = models.DateTimeField(auto_now_add=True)

    capacity = models.PositiveIntegerField(
        null=True,
        blank=True
    )

    price_per_person = models.DecimalField(
        max_digits=6,
        decimal_places=2,
        null=True,
        blank=True
    )

    def __str__(self):
        return self.title



class EventParticipant(models.Model):

    ROLE_CHOICES = [
        ("DRIVER", "Driver"),
        ("PASSENGER", "Passenger"),
    ]

    event = models.ForeignKey(
        Event,
        on_delete=models.CASCADE,
        related_name="participants"
    )

    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE
    )

    role = models.CharField(
        max_length=20,
        choices=ROLE_CHOICES
    )

    joined_at = models.DateTimeField(
        auto_now_add=True
    )

    seats_offered = models.PositiveIntegerField(
        default=0
    )

    seats_requested = models.PositiveIntegerField(
        default=1
    )