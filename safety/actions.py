from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from connections.models import ConnectionRequest
from events.models import Event, Rsvp
from marketplace.models import Listing
from notifications.models import Notification

from .models import Block


@transaction.atomic
def block_user(blocker, blocked):
    block, created = Block.objects.get_or_create(blocker=blocker, blocked=blocked)

    ConnectionRequest.between(blocker, blocked).delete()

    today = timezone.localdate()
    shared = Rsvp.objects.filter(
        Q(user=blocked, event__creator=blocker) | Q(user=blocker, event__creator=blocked),
        event__date__gte=today,
    )
    event_ids = set(shared.values_list("event_id", flat=True))
    shared.delete()
    if event_ids:
        # Imported here to avoid a circular import (events.views imports connections)
        from events.views import _promote_from_waitlist
        for event in Event.objects.select_for_update().filter(id__in=event_ids):
            _promote_from_waitlist(event)

    pending = Listing.objects.select_for_update().filter(
        Q(seller=blocker, buyer=blocked) | Q(seller=blocked, buyer=blocker),
        status=Listing.RESERVED,
    )
    for listing in pending:
        listing._changed_by = blocker
        listing.status = Listing.AVAILABLE
        listing.buyer = None
        listing.reserved_at = None
        listing.save(update_fields=["status", "buyer", "reserved_at"])

    # Clear the blocker's alerts about the person they blocked
    Notification.objects.filter(recipient=blocker, actor=blocked).delete()

    return block, created