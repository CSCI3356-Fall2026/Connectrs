from django.contrib import admin
from django.urls import reverse
from django.utils import timezone
from django.utils.html import format_html

from .models import Club, ClubMembership, ClubRequest


def _decide(modeladmin, request, queryset, status):
    decided = 0
    for club_request in queryset.filter(status=ClubRequest.PENDING):
        if status == ClubRequest.APPROVED:
            # Approving makes the club active. The requester is its first ambassador.
            club = club_request.club
            if club is None:
                # Older requests have no club yet
                club = Club.objects.filter(name__iexact=club_request.club_name).first()
                if club is None:
                    club = Club(name=club_request.club_name)
                club_request.club = club
            club.status = Club.ACTIVE
            club.save()
            club.managers.add(club_request.requester)
        elif club_request.club is not None:
            # Denied: the pending club is removed, which frees the name
            club_request.club.delete()
            club_request.club = None

        club_request.status = status
        club_request.decided_at = timezone.now()
        club_request.decided_by = request.user
        # Proof of role is only kept until a decision is made
        if club_request.document:
            club_request.document.delete(save=False)
        club_request.save()
        decided += 1
    modeladmin.message_user(request, f"{decided} request(s) marked {status.lower()}.")


@admin.action(description="Approve selected requests")
def approve_requests(modeladmin, request, queryset):
    _decide(modeladmin, request, queryset, ClubRequest.APPROVED)


@admin.action(description="Deny selected requests")
def deny_requests(modeladmin, request, queryset):
    _decide(modeladmin, request, queryset, ClubRequest.DENIED)


@admin.register(ClubRequest)
class ClubRequestAdmin(admin.ModelAdmin):
    list_display = ("club_name", "requester", "status", "created_at", "document_link")
    list_filter = ("status",)
    search_fields = ("club_name", "requester__email")
    actions = [approve_requests, deny_requests]

    # Decisions are made with the actions above, so every field is read-only
    readonly_fields = (
        "requester", "club_name", "explanation", "document_link",
        "status", "created_at", "decided_at", "decided_by",
    )
    fields = readonly_fields

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def document_link(self, obj):
        if not obj.document:
            return "Deleted after decision"
        return format_html('<a href="{}">Download</a>', reverse("club_document", args=[obj.pk]))
    document_link.short_description = "Proof of role"


@admin.register(Club)
class ClubAdmin(admin.ModelAdmin):
    list_display = ("name", "status", "join_policy", "created_at")
    list_filter = ("status", "join_policy")
    search_fields = ("name", "managers__email")
    filter_horizontal = ("managers",)
    fields = ("name", "status", "join_policy", "managers")


@admin.register(ClubMembership)
class ClubMembershipAdmin(admin.ModelAdmin):
    list_display = ("user", "club", "status", "created_at")
    list_filter = ("status",)
    search_fields = ("club__name", "user__email")
