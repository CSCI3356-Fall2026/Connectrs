from django.contrib import admin
from .models import Event, Rsvp


@admin.register(Event)
class EventAdmin(admin.ModelAdmin):
    list_display = ("title", "event_type", "date", "time", "creator")
    list_filter = ("event_type", "date")
    search_fields = ("title", "description", "location", "origin", "destination")


@admin.register(Rsvp)
class RsvpAdmin(admin.ModelAdmin):
    list_display = ("event", "user", "seats_offered", "created_at")
    search_fields = ("event__title", "user__username")
