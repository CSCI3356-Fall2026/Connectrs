from django import forms
from .models import Event


class EventForm(forms.ModelForm):

    class Meta:
        model = Event

        fields = [
            "title",
            "event_type",
            "description",
            "date",
            "time",
            "origin",
            "destination",
            "capacity",
            "price_per_person",
        ]