from django.urls import path
from . import views

urlpatterns = [
    path("", views.events, name="events"),
    path("create/", views.create_event, name="create_event"),
    path("<int:event_id>/", views.event_detail, name="event_detail"),
    path("<int:event_id>/rsvp/", views.event_rsvp, name="event_rsvp"),
    path("<int:event_id>/photo/", views.event_photo, name="event_photo"),
]
