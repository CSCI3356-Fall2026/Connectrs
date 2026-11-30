from django.contrib import admin
from .models import Listing


@admin.register(Listing)
class ListingAdmin(admin.ModelAdmin):
    list_display = ("title", "seller", "price", "category", "status", "buyer", "created_at")
    list_filter = ("status", "category", "condition")
    search_fields = ("title", "description", "seller__username", "buyer__username")