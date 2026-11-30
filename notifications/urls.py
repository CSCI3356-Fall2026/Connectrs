from django.urls import path

from . import views

urlpatterns = [
    path("", views.notification_list, name="notifications"),
    path("<int:pk>/open/", views.open_notification, name="notification_open"),
    path("read-all/", views.mark_all_read, name="notifications_read_all"),
    path("unread/", views.unread, name="notifications_unread"),
]
