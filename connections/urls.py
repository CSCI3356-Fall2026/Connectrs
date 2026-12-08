from django.urls import path
from . import views

urlpatterns = [
    path("", views.connections, name="connections"),
    path("connect/<int:user_id>/", views.send_request, name="connection_send"),
    path("requests/<int:pk>/<str:action>/", views.respond, name="connection_respond"),
    path("activity/", views.activity, name="activity"),
    path("live/", views.live_status, name="live_status"),
    path("messages/<int:user_id>/poll/", views.thread_poll, name="thread_poll"),
    path("messages/events/<int:event_id>/", views.inbox, name="event_chat"),
    path("messages/events/<int:event_id>/poll/", views.event_thread_poll, name="event_thread_poll"),
    path("messages/", views.inbox, name="inbox"),
    path("messages/<int:user_id>/", views.inbox, name="thread"),
]
