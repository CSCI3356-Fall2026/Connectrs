from django.urls import path

from . import views

urlpatterns = [
    path("block/<int:user_id>/", views.block, name="block_user"),
    path("unblock/<int:user_id>/", views.unblock, name="unblock_user"),
    path("report/<int:user_id>/", views.report, name="report_user"),
    path("blocked/", views.blocked_list, name="blocked_list"),
]