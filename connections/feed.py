"""The activity feed: what the people you're connected with have been doing.

Nothing is stored for the feed. It is built on request from events, RSVPs, new connections
and marketplace listings, so it is always in step with the rest of the site."""
from django.db.models import F, Q
from django.urls import reverse
from django.utils import timezone

from events.models import Event, Rsvp
from marketplace.models import Listing

from .models import ConnectionRequest


def friend_ids(me):
    """Ids of everyone you have an accepted connection with."""
    pairs = ConnectionRequest.objects.filter(
        Q(from_user=me) | Q(to_user=me), status=ConnectionRequest.Status.ACCEPTED
    ).values_list("from_user_id", "to_user_id")
    return {b if a == me.id else a for a, b in pairs}


def build_feed(me, limit=30):
    """Newest-first list of what your connections have done. Each item is a dict with
    `who` (the connection), `kind`, `verb`, `target`, `extra`, `url` and `when`."""
    friends = friend_ids(me)
    if not friends:
        return []
    today = timezone.localdate()
    items = []

    # Events they posted (only ones that haven't happened yet)
    for e in (
        Event.objects.filter(creator_id__in=friends, date__gte=today)
        .select_related("creator__profile", "club").order_by("-created_at")[:limit]
    ):
        items.append({
            "who": e.creator, "kind": "event", "when": e.created_at,
            "verb": "posted", "target": e.title,
            "extra": f"for {e.club.name}" if e.club else "",
            "url": reverse("event_detail", args=[e.id]),
        })

    # Events they're going to. Their own events already show up as "posted".
    for r in (
        Rsvp.objects.filter(user_id__in=friends, status=Rsvp.GOING, event__date__gte=today)
        .exclude(event__creator_id=F("user_id"))
        .select_related("user__profile", "event").order_by("-created_at")[:limit]
    ):
        items.append({
            "who": r.user, "kind": "going", "when": r.created_at,
            "verb": "is going to", "target": r.event.title, "extra": "",
            "url": reverse("event_detail", args=[r.event_id]),
        })

    # Things they're selling
    for listing in (
        Listing.objects.filter(seller_id__in=friends, status=Listing.AVAILABLE)
        .select_related("seller__profile").order_by("-created_at")[:limit]
    ):
        items.append({
            "who": listing.seller, "kind": "listing", "when": listing.created_at,
            "verb": "is selling", "target": listing.title, "extra": f"${listing.price}",
            "url": reverse("listing_detail", args=[listing.id]),
        })

    # New connections between a friend and someone else. Yours are left out: you know.
    for c in (
        ConnectionRequest.objects.filter(status=ConnectionRequest.Status.ACCEPTED, responded_at__isnull=False)
        .filter(Q(from_user_id__in=friends) | Q(to_user_id__in=friends))
        .exclude(Q(from_user=me) | Q(to_user=me))
        .select_related("from_user__profile", "to_user__profile").order_by("-responded_at")[:limit]
    ):
        # Name the friend first. If both are friends of yours, the one who sent the request.
        who, other = (c.from_user, c.to_user) if c.from_user_id in friends else (c.to_user, c.from_user)
        items.append({
            "who": who, "kind": "connection", "when": c.responded_at,
            "verb": "connected with", "target": other.get_full_name() or other.username, "extra": "",
            "url": reverse("student_profile", args=[other.id]),
        })

    items.sort(key=lambda i: i["when"], reverse=True)
    return items[:limit]
