from django.urls import path
from . import views

urlpatterns = [
    path("", views.marketplace, name="marketplace"),
    path("sell/", views.create_listing, name="create_listing"),
    path("<int:listing_id>/", views.listing_detail, name="listing_detail"),
    path("<int:listing_id>/edit/", views.edit_listing, name="edit_listing"),
    path("<int:listing_id>/buy/", views.listing_buy, name="listing_buy"),
    path("<int:listing_id>/cancel/", views.listing_cancel, name="listing_cancel"),
    path("<int:listing_id>/manage/", views.listing_manage, name="listing_manage"),
    path("<int:listing_id>/delete/", views.listing_delete, name="listing_delete"),
    path("<int:listing_id>/photo/", views.listing_photo, name="listing_photo"),
]