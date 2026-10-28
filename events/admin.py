from django.contrib import admin
from .models import Event, Rsvp, Tag


@admin.register(Event)
class EventAdmin(admin.ModelAdmin):
    list_display = ("title", "event_type", "date", "time", "creator")
    list_filter = ("event_type", "date")
    search_fields = ("title", "description", "location", "origin", "destination")


@admin.register(Tag)
class TagAdmin(admin.ModelAdmin):
    search_fields = ("name",)


@admin.register(Rsvp)
class RsvpAdmin(admin.ModelAdmin):
    list_display = ("event", "user", "status", "seats_offered", "created_at")
    list_filter = ("status",)
    search_fields = ("event__title", "user__username")
