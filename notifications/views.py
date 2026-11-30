from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.timesince import timesince
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from .models import Notification
from .utils import unread_count

ICONS = {
    Notification.Kind.CONNECTION_REQUEST: "person",
    Notification.Kind.CONNECTION_ACCEPTED: "person",
    Notification.Kind.MESSAGE: "chat",
    Notification.Kind.RSVP: "event",
    Notification.Kind.RIDE_CLAIMED: "car",
    Notification.Kind.WAITLIST_PROMOTED: "event",
    Notification.Kind.LISTING_CLAIMED: "tag",
    Notification.Kind.LISTING_SOLD: "tag",
    Notification.Kind.LISTING_RELEASED: "tag",

}


def when(dt):
    """'Just now', or '5 minutes ago', '2 days ago' and so on."""
    if (timezone.now() - dt).total_seconds() < 60:
        return "Just now"
    return f"{timesince(dt, depth=1)} ago"


@login_required
def notification_list(request):
    items = request.user.notifications.select_related("actor")[:50]
    return render(request, "notifications/list.html", {
        "items": [{"n": n, "icon": ICONS.get(n.kind, "event"), "when": when(n.created_at)} for n in items],
        "has_unread": any(n.read_at is None for n in items),
    })


@login_required
def open_notification(request, pk):
    """Mark one notification read, then go where it points."""
    # Only the person it was sent to can open it
    n = get_object_or_404(Notification, pk=pk, recipient=request.user)
    if n.read_at is None:
        n.read_at = timezone.now()
        n.save(update_fields=["read_at"])
    if n.link and url_has_allowed_host_and_scheme(n.link, allowed_hosts={request.get_host()}):
        return redirect(n.link)
    return redirect("notifications")


@login_required
@require_POST
def mark_all_read(request):
    request.user.notifications.filter(read_at__isnull=True).update(read_at=timezone.now())
    return redirect("notifications")


@login_required
def unread(request):
    """Small JSON the bell checks every few seconds."""
    return JsonResponse({"unread": unread_count(request.user)})
