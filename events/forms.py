from decimal import Decimal, InvalidOperation

from django import forms
from django.core.exceptions import ValidationError
from django.utils import timezone

from .models import Event, Rsvp

# Accept what people actually type, not just the browser's date picker format
DATE_FORMATS = ["%Y-%m-%d", "%m/%d/%Y", "%m/%d/%y", "%b %d, %Y", "%B %d, %Y"]
TIME_FORMATS = ["%H:%M", "%H:%M:%S", "%I:%M %p", "%I:%M%p", "%I %p", "%I%p"]

MAX_SEATS = 50
MAX_PRICE = Decimal("9999.99")

# Which fields show for which type, used by static/js/create_event.js.
# types: event types the row appears for.
# rides: for social events, only show when ride_setting is one of these.
FIELD_ROWS = {
    "event_type": {},
    "title": {},
    "description": {},
    "date": {},
    "time": {},
    "location": {"types": "SOCIAL"},
    "ride_setting": {"types": "SOCIAL"},
    "origin": {"types": "REQUEST RIDESHARE SOCIAL", "rides": "PROVIDED"},
    "destination": {"types": "REQUEST RIDESHARE"},
    "capacity": {"types": "RIDESHARE SOCIAL", "rides": "PROVIDED"},
    "price_per_person": {"types": "REQUEST RIDESHARE SOCIAL", "rides": "PROVIDED"},
}


def row_visible(rule, event_type, setting):
    """Same rule as the script in create_event.html. Keep them in step."""
    types = rule.get("types")
    if not types:
        return True
    if event_type not in types.split():
        return False
    rides = rule.get("rides")
    if rides and event_type == Event.SOCIAL:
        return setting in rides.split()
    return True


class EventForm(forms.ModelForm):

    event_type = forms.ChoiceField(
        choices=[("", "Choose a type…")] + Event.EVENT_TYPES,
        label="Type",
    )

    ride_setting = forms.ChoiceField(
        choices=Event.RIDE_SETTINGS,
        label="Rides",
        required=False,
        initial=Event.NO_RIDES,
    )

    date = forms.DateField(
        label="Date",
        input_formats=DATE_FORMATS,
        widget=forms.DateInput(attrs={"type": "date"}),
    )

    time = forms.TimeField(
        label="Time",
        input_formats=TIME_FORMATS,
        widget=forms.TimeInput(attrs={"type": "time"}),
        help_text="For example 6:30 PM or 18:30.",
    )

    capacity = forms.IntegerField(
        label="Riders or seats",
        required=False,
        min_value=1,
        max_value=MAX_SEATS,
        help_text="Rideshare: how many riders you want. Social event with a ride: seats you have.",
        widget=forms.NumberInput(attrs={"min": 1, "max": MAX_SEATS, "step": 1}),
    )

    # Text, not a number box, so "$12.50" and "12.50" both work
    price_per_person = forms.CharField(
        label="Price per person",
        required=False,
        help_text="Optional. Enter 0 for free, or something like 12.50.",
        widget=forms.TextInput(attrs={"inputmode": "decimal", "placeholder": "0.00"}),
    )

    class Meta:
        model = Event

        fields = [
            "event_type",
            "title",
            "description",
            "date",
            "time",
            "location",
            "ride_setting",
            "origin",
            "destination",
            "capacity",
            "price_per_person",
        ]

        labels = {
            "origin": "Starting point or pickup",
            "destination": "Destination",
        }

        help_texts = {
            "location": "Where it's happening, like Corcoran Commons or Mods.",
            "origin": "Ride requests and rideshares: where the ride starts. Social events: pickup point, only if you are providing the ride.",
            "destination": "Where the ride is going.",
        }

        widgets = {
            "title": forms.TextInput(attrs={"maxlength": 100, "placeholder": "Friday study break"}),
            "description": forms.Textarea(attrs={"rows": 4, "placeholder": "What's the plan?"}),
            "location": forms.TextInput(attrs={"maxlength": 200, "placeholder": "Corcoran Commons"}),
            "origin": forms.TextInput(attrs={"maxlength": 200, "placeholder": "Chestnut Hill"}),
            "destination": forms.TextInput(attrs={"maxlength": 200, "placeholder": "Logan Airport"}),
        }

    # Hidden fields (like origin for a social event) must not block submit
    use_required_attribute = False

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["date"].widget.attrs["min"] = timezone.localdate().isoformat()

    @property
    def rows(self):
        """Each field, with the data attributes the page script uses,
        and whether it should start hidden for the current choices."""
        event_type = self["event_type"].value()
        setting = self["ride_setting"].value() or Event.NO_RIDES
        for field in self:
            rule = FIELD_ROWS.get(field.name, {})
            yield {
                "field": field,
                "types": rule.get("types", ""),
                "rides": rule.get("rides", ""),
                "hidden": not row_visible(rule, event_type, setting),
            }

    def clean_title(self):
        title = self.cleaned_data.get("title", "").strip()
        if not title:
            raise ValidationError("Give your event a title.")
        return title

    def clean_date(self):
        date = self.cleaned_data.get("date")
        if date and date < timezone.localdate():
            raise ValidationError("Pick today or a date in the future.")
        return date

    def clean_price_per_person(self):
        raw = (self.cleaned_data.get("price_per_person") or "").strip()
        if not raw:
            return None

        # Allow "$", commas, and spaces: "$1,200.00" and " 12.50 " both work
        cleaned = raw.replace("$", "").replace(",", "").replace(" ", "")

        try:
            value = Decimal(cleaned)
        except InvalidOperation:
            raise ValidationError("Enter a price like 5 or 12.50.")

        if not value.is_finite():
            raise ValidationError("Enter a price like 5 or 12.50.")
        if value < 0:
            raise ValidationError("Price can't be negative.")
        if value > MAX_PRICE:
            raise ValidationError(f"Price must be ${MAX_PRICE} or less.")
        if value != value.quantize(Decimal("0.01")):
            raise ValidationError("Use at most two decimal places, like 12.50.")

        return value.quantize(Decimal("0.01"))

    def clean(self):
        data = super().clean()
        event_type = data.get("event_type")
        date = data.get("date")
        time = data.get("time")

        # A time earlier today is not useful
        if date and time and date == timezone.localdate():
            now = timezone.localtime().time().replace(second=0, microsecond=0)
            if time < now:
                self.add_error("time", "That time has already passed today.")

        if event_type in (Event.REQUEST, Event.RIDESHARE):
            if not data.get("origin"):
                self.add_error("origin", "Rides need a starting point.")
            if not data.get("destination"):
                self.add_error("destination", "Rides need a destination.")
            # Fields that only belong to social events
            data["location"] = ""
            data["ride_setting"] = ""
            if event_type == Event.REQUEST:
                data["capacity"] = None

        elif event_type == Event.SOCIAL:
            if not data.get("location"):
                self.add_error("location", "Social events need a location.")

            setting = data.get("ride_setting") or Event.NO_RIDES
            data["ride_setting"] = setting
            data["destination"] = ""

            if setting == Event.NO_RIDES:
                data["origin"] = ""
                data["capacity"] = None
                data["price_per_person"] = None
            elif setting == Event.DRIVERS_WELCOME:
                # Drivers offer their own seats and pickups through RSVP
                data["origin"] = ""
                data["capacity"] = None
                data["price_per_person"] = None
            elif setting == Event.RIDE_PROVIDED:
                if not data.get("origin"):
                    self.add_error("origin", "Give the pickup point for the ride.")

        return data


class RsvpForm(forms.Form):

    ACTIONS = [("join", "Join"), ("leave", "Leave")]

    action = forms.ChoiceField(choices=ACTIONS)

    seats_offered = forms.IntegerField(
        required=False,
        min_value=0,
        max_value=Rsvp.MAX_SEATS,
        initial=0,
        label="Seats I can drive",
        help_text="Leave at 0 if you're not driving.",
    )

    def clean_seats_offered(self):
        return self.cleaned_data.get("seats_offered") or 0
