from django.contrib import admin

from .models import Interest, Profile


@admin.register(Interest)
class InterestAdmin(admin.ModelAdmin):
    list_display = ("name", "category")
    list_filter = ("category",)
    search_fields = ("name",)


@admin.register(Profile)
class ProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "class_year", "major", "push_notifications", "luggage_space_required")
    filter_horizontal = ("interests",)
