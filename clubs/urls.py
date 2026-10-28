from django.urls import path
from . import views

urlpatterns = [
    path("request/", views.request_club, name="request_club"),
    path("request/sent/", views.request_sent, name="club_request_sent"),
    path("documents/<int:request_id>/", views.club_document, name="club_document"),
]
