import os
import re
from decimal import Decimal, InvalidOperation

from django import forms
from django.core.exceptions import ValidationError
from django.utils import timezone

from clubs.models import Club

from .models import Event, Rsvp, Tag

# Accept what people actually type, not just the browser's date picker format
DATE_FORMATS = ["%Y-%m-%d", "%m/%d/%Y", "%m/%d/%y", "%b %d, %Y", "%B %d, %Y"]
TIME_FORMATS = ["%H:%M", "%H:%M:%S", "%I:%M %p", "%I:%M%p", "%I %p", "%I%p"]

MAX_CAPACITY = 1000
MAX_PHOTO_BYTES = 5 * 1024 * 1024

# Allowed photo types, by file extension, and the first bytes each one must start with
PHOTO_TYPES = {
    ".jpg": "jpeg",
    ".jpeg": "jpeg",
    ".png": "png",
    ".gif": "gif",
    ".webp": "webp",
}


def _has_image_signature(head, kind):
    if kind == "jpeg":
        return head.startswith(b"\xff\xd8\xff")
    if kind == "png":
        return head.startswith(b"\x89PNG\r\n\x1a\n")
    if kind == "gif":
        return head[:6] in (b"GIF87a", b"GIF89a")
    if kind == "webp":
        return head[:4] == b"RIFF" and head[8:12] == b"WEBP"
    return False
MAX_PRICE = Decimal("9999.99")

# Tags creators can tick. Custom tags can be typed in addition.
STARTER_TAGS = ["food", "study", "sports", "music", "outdoors", "club", "free", "late night"]
MAX_TAGS = 5
TAG_PATTERN = re.compile(r"^[a-z0-9][a-z0-9 \-]{0,23}$")


def normalize_tag(raw):
    return " ".join(raw.lower().split())


# Which fields show for which type, used by the page script in create_event.html.
# types: event types the row appears for.
# rides: for social events, only show when ride_setting is one of these.
# Rows not listed here always show.
FIELD_ROWS = {
    "location": {"types": "SOCIAL"},
    "ride_setting": {"types": "SOCIAL"},
    "origin": {"types": "REQUEST RIDESHARE SOCIAL", "rides": "PROVIDED"},
    "destination": {"types": "REQUEST RIDESHARE"},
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

    club = forms.ModelChoiceField(
        queryset=Club.objects.none(),
        required=False,
        label="Post as",
        empty_label="Me",
        help_text="Leave on Me to post as yourself. Only clubs you manage are listed.",
    )

    starter_tags = forms.MultipleChoiceField(
        choices=[(tag, tag.title()) for tag in STARTER_TAGS],
        required=False,
        widget=forms.CheckboxSelectMultiple,
        label="Tags",
    )

    custom_tags = forms.CharField(
        label="Add your own tags",
        required=False,
        help_text="Separate with commas. Up to 5 tags total.",
        widget=forms.TextInput(attrs={"maxlength": 200, "placeholder": "board games, bring a friend"}),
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
        label="Capacity",
        required=False,
        min_value=1,
        max_value=MAX_CAPACITY,
        help_text="Max people going. Anyone past this goes on the waitlist. Leave blank for no limit.",
        widget=forms.NumberInput(attrs={"min": 1, "max": MAX_CAPACITY, "step": 1}),
    )

    # Text, not a number box, so "$12.50" and "12.50" both work
    price_per_person = forms.CharField(
        label="Price per person",
        required=False,
        help_text="Optional. Enter 0 for free, or something like 12.50.",
        widget=forms.TextInput(attrs={"inputmode": "decimal", "placeholder": "0.00"}),
    )

    field_order = [
        "event_type",
        "club",
        "title",
        "description",
        "starter_tags",
        "custom_tags",
        "date",
        "time",
        "location",
        "ride_setting",
        "origin",
        "destination",
        "capacity",
        "price_per_person",
    ]

    class Meta:
        model = Event

        fields = [
            "event_type",
            "club",
            "title",
            "description",
            "photo",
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
            "photo": "Optional. JPG, PNG, GIF, or WebP, 5 MB max.",
        }

        widgets = {
            "photo": forms.ClearableFileInput(attrs={"accept": ".jpg,.jpeg,.png,.gif,.webp"}),
            "title": forms.TextInput(attrs={"maxlength": 100, "placeholder": "Friday study break"}),
            "description": forms.Textarea(attrs={"rows": 4, "placeholder": "What's the plan?"}),
            "location": forms.TextInput(attrs={"maxlength": 200, "placeholder": "Corcoran Commons"}),
            "origin": forms.TextInput(attrs={"maxlength": 200, "placeholder": "Chestnut Hill"}),
            "destination": forms.TextInput(attrs={"maxlength": 200, "placeholder": "Logan Airport"}),
        }

    # Hidden fields (like origin for a social event) must not block submit
    use_required_attribute = False

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["date"].widget.attrs["min"] = timezone.localdate().isoformat()

        # Only clubs the user manages can be picked. No clubs, no club field.
        # Only approved clubs can post events
        managed = (
            user.managed_clubs.filter(status=Club.ACTIVE)
            if user and user.is_authenticated else Club.objects.none()
        )
        if managed.exists():
            self.fields["club"].queryset = managed
        else:
            del self.fields["club"]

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

    def clean_photo(self):
        photo = self.cleaned_data.get("photo")
        if not photo:
            return photo

        kind = PHOTO_TYPES.get(os.path.splitext(photo.name.lower())[1])
        if kind is None:
            raise ValidationError("Upload a JPG, PNG, GIF, or WebP image.")
        if photo.size > MAX_PHOTO_BYTES:
            raise ValidationError("The photo must be 5 MB or smaller.")

        # Check the file's contents, not just its name
        head = photo.read(12)
        photo.seek(0)
        if not _has_image_signature(head, kind):
            raise ValidationError("That file isn't a valid image.")
        return photo

    def clean_date(self):
        date = self.cleaned_data.get("date")
        if date and date < timezone.localdate():
            raise ValidationError("Pick today or a date in the future.")
        return date

    def clean_custom_tags(self):
        names = []
        for part in (self.cleaned_data.get("custom_tags") or "").split(","):
            name = normalize_tag(part)
            if not name:
                continue
            if not TAG_PATTERN.match(name):
                raise ValidationError(
                    f"'{part.strip()}' isn't a valid tag. Use letters, numbers, "
                    "spaces, or hyphens, up to 24 characters."
                )
            names.append(name)
        return names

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

        elif event_type == Event.SOCIAL:
            if not data.get("location"):
                self.add_error("location", "Social events need a location.")

            setting = data.get("ride_setting") or Event.NO_RIDES
            data["ride_setting"] = setting
            data["destination"] = ""

            if setting == Event.NO_RIDES:
                data["origin"] = ""
                data["price_per_person"] = None
            elif setting == Event.DRIVERS_WELCOME:
                # Drivers offer their own seats and pickups through RSVP
                data["origin"] = ""
                data["price_per_person"] = None
            elif setting == Event.RIDE_PROVIDED:
                if not data.get("origin"):
                    self.add_error("origin", "Give the pickup point for the ride.")

        # Tags: starter picks plus custom ones, no repeats, capped
        names = list(dict.fromkeys(
            (data.get("starter_tags") or []) + (data.get("custom_tags") or [])
        ))
        if len(names) > MAX_TAGS:
            self.add_error("custom_tags", f"Up to {MAX_TAGS} tags per event.")
        data["tag_names"] = names

        return data

    def save_tags(self, event):
        """Call after the event is saved. Tags are shared across events."""
        tags = [Tag.objects.get_or_create(name=name)[0] for name in self.cleaned_data.get("tag_names", [])]
        event.tags.set(tags)


class EventLogisticsForm(forms.ModelForm):
    class Meta:
        model = Event
        fields = ["date", "time", "location", "origin", "destination"]
        labels = {"origin": "Pickup point"}
        widgets = {
            "date": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
            "time": forms.TimeInput(format="%H:%M:%S", attrs={"type": "time", "step": 1}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        event = self.instance
        if event.event_type == Event.SOCIAL:
            del self.fields["destination"]
            if event.ride_setting != Event.RIDE_PROVIDED:
                del self.fields["origin"]
        else:
            del self.fields["location"]
        for field in self.fields.values():
            field.required = True

    def clean(self):
        data = super().clean()
        date, time = data.get("date"), data.get("time")
        now = timezone.localtime()
        if date and date < now.date():
            self.add_error("date", "Pick today or a future date.")
        elif date == now.date() and time and time < now.time().replace(second=0, microsecond=0):
            self.add_error("time", "That time has already passed today.")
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
