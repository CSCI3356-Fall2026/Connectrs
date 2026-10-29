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
    path("<int:club_id>/manage/", views.club_manage, name="club_manage"),
]
print("urls written")
