from django.urls import path
from django.views.generic import RedirectView
from . import views

urlpatterns = [
    path("<int:event_id>/chat/", RedirectView.as_view(pattern_name="event_chat")),
    path("", views.events, name="events"),
    path("version/", views.events_version, name="events_version"),
    path("create/", views.create_event, name="create_event"),
    path("<int:event_id>/", views.event_detail, name="event_detail"),
    path("<int:event_id>/edit/", views.edit_event, name="edit_event"),
    path("<int:event_id>/rsvp/", views.event_rsvp, name="event_rsvp"),
    path("<int:event_id>/paid/", views.event_paid, name="event_paid"),
    path("<int:event_id>/delete/", views.event_delete, name="event_delete"),
    path("<int:event_id>/photo/", views.event_photo, name="event_photo"),
]
