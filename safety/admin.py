from django.contrib import admin
from django.contrib.auth import get_user_model
from django.utils import timezone

from .models import Block, Report


def _close(modeladmin, request, queryset, status):
    done = queryset.filter(status=Report.OPEN).update(
        status=status, reviewed_at=timezone.now(), reviewed_by=request.user,
    )
    modeladmin.message_user(request, f"{done} report(s) updated.")


@admin.action(description="Mark selected reports as action taken")
def mark_reviewed(modeladmin, request, queryset):
    _close(modeladmin, request, queryset, Report.REVIEWED)


@admin.action(description="Dismiss selected reports")
def dismiss(modeladmin, request, queryset):
    _close(modeladmin, request, queryset, Report.DISMISSED)


@admin.action(description="Deactivate the reported students")
def deactivate_reported(modeladmin, request, queryset):
    ids = set(queryset.values_list("reported_id", flat=True))
    count = get_user_model().objects.filter(id__in=ids, is_superuser=False).update(is_active=False)
    _close(modeladmin, request, queryset, Report.REVIEWED)
    modeladmin.message_user(request, f"{count} student(s) deactivated.")


@admin.register(Report)
class ReportAdmin(admin.ModelAdmin):
    list_display = ("reported", "reason", "reporter", "status", "created_at", "times_reported")
    list_filter = ("status", "reason")
    search_fields = ("reported__username", "reported__first_name", "reported__last_name", "details")
    readonly_fields = ("reporter", "reported", "reason", "details", "created_at", "reviewed_at", "reviewed_by")
    actions = [mark_reviewed, dismiss, deactivate_reported]

    @admin.display(description="Total reports")
    def times_reported(self, obj):
        return Report.objects.filter(reported=obj.reported).count()


@admin.register(Block)
class BlockAdmin(admin.ModelAdmin):
    list_display = ("blocker", "blocked", "created_at")
    search_fields = ("blocker__username", "blocked__username")