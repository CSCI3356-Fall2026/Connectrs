from django.urls import path
from . import views

urlpatterns = [
    path("", views.club_list, name="club_list"),
    path("request/", views.request_club, name="request_club"),
    path("request/sent/", views.request_sent, name="club_request_sent"),
    path("documents/<int:request_id>/", views.club_document, name="club_document"),
    path("<int:club_id>/", views.club_detail, name="club_detail"),
    path("<int:club_id>/join/", views.club_join, name="club_join"),
    path("<int:club_id>/leave/", views.club_leave, name="club_leave"),
    path("<int:club_id>/withdraw/", views.club_withdraw, name="club_withdraw"),
    path("<int:club_id>/manage/", views.club_manage, name="club_manage"),
    path("<int:club_id>/edit/", views.club_edit, name="club_edit"),
    path("<int:club_id>/photo/", views.club_photo, name="club_photo"),
    path("<int:club_id>/invite/", views.club_invite, name="club_invite"),
    path("<int:club_id>/step-down/", views.club_step_down, name="club_step_down"),
    path("invites/<int:invite_id>/respond/", views.club_invite_respond, name="club_invite_respond"),
]
