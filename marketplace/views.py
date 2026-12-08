import mimetypes
from urllib.parse import urlencode

from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from connections.models import ConnectionRequest
from events.payments import cashapp_link, venmo_link
from safety.models import Block

from .forms import ListingForm
from .models import Listing

CATEGORY_FILTERS = {"all": "All"} | {key.lower(): label for key, label in Listing.CATEGORIES}


@login_required
def marketplace(request):
    category = request.GET.get("category", "all")
    if category not in CATEGORY_FILTERS:
        category = "all"
    q = request.GET.get("q", "").strip()

    # Sold items come off the board. Pending ones stay, marked, in case the sale falls through.
    qs = Listing.objects.exclude(status=Listing.SOLD).select_related("seller")
    qs = qs.exclude(seller_id__in=Block.hidden_ids(request.user))
    if category != "all":
        qs = qs.filter(category=category.upper())
    if q:
        qs = qs.filter(Q(title__icontains=q) | Q(description__icontains=q))
    listings = list(qs)

    def url_with(**changes):
        params = {"category": category, "q": q, **changes}
        params = {k: v for k, v in params.items() if v and v != "all"}
        return reverse("marketplace") + ("?" + urlencode(params) if params else "")

    return render(request, "marketplace/marketplace.html", {
        "listings": listings,
        "result_count": len(listings),
        "heading": CATEGORY_FILTERS[category] if category != "all" else "All listings",
        "category_chips": [
            {"label": label, "url": url_with(category=key), "active": key == category}
            for key, label in CATEGORY_FILTERS.items()
        ],
        "category": category,
        "q": q,
        "has_filters": bool(q or category != "all"),
        "clear_filters_url": reverse("marketplace"),
    })


@login_required
def create_listing(request):
    if request.method == "POST":
        form = ListingForm(request.POST, request.FILES)
        if form.is_valid():
            listing = form.save(commit=False)
            listing.seller = request.user
            listing.save()
            return redirect("listing_detail", listing_id=listing.id)
    else:
        form = ListingForm()

    return render(request, "marketplace/listing_form.html", {"form": form, "editing": False})


@login_required
def edit_listing(request, listing_id):
    """Sellers can change a listing until someone buys it."""
    listing = get_object_or_404(Listing, id=listing_id, seller=request.user, status=Listing.AVAILABLE)
    old_photo = listing.photo.name if listing.photo else ""

    if request.method == "POST":
        form = ListingForm(request.POST, request.FILES, instance=listing)
        if form.is_valid():
            listing = form.save()
            new_photo = listing.photo.name if listing.photo else ""
            if old_photo and old_photo != new_photo:
                transaction.on_commit(lambda: listing.photo.storage.delete(old_photo))
            return redirect("listing_detail", listing_id=listing.id)
    else:
        form = ListingForm(instance=listing)

    return render(request, "marketplace/listing_form.html", {
        "form": form,
        "editing": True,
        "listing": listing,
    })


@login_required
def listing_detail(request, listing_id):
    listing = get_object_or_404(Listing.objects.select_related("seller__profile", "buyer"), id=listing_id)
    is_seller = listing.seller_id == request.user.id
    is_buyer = listing.buyer_id == request.user.id

    # Sold listings are only visible to the two people in the sale
    if listing.status == Listing.SOLD and not (is_seller or is_buyer):
        raise Http404("This item has been sold.")
    if not (is_seller or is_buyer) and Block.exists_between(request.user, listing.seller_id):
        raise Http404

    # Buyer and seller need to be connected to message about pickup
    other = listing.buyer if is_seller else listing.seller
    connection = ConnectionRequest.between(request.user, other).first() if other and other != request.user else None

    return render(request, "marketplace/listing_detail.html", {
        "listing": listing,
        "is_seller": is_seller,
        "is_buyer": is_buyer,
        "other": other,
        "connection": connection,
        "is_connected": bool(connection and connection.status == ConnectionRequest.Status.ACCEPTED),
        "payment": _payment_links(listing) if is_buyer else None,
    })


def _payment_links(listing):
    """Venmo and Cash App buttons for the buyer, using the seller's handles from their
    profile. Same links as ride payments. Only the buyer of a pending, paid item sees them."""
    if listing.status != Listing.RESERVED or listing.is_free:
        return None
    profile = getattr(listing.seller, "profile", None)
    venmo = getattr(profile, "venmo_username", "")
    cashapp = getattr(profile, "cashapp_tag", "")
    note = f"Connectrs marketplace: {listing.title}"[:100]
    return {
        "venmo_url": venmo_link(venmo, listing.price, note) if venmo else "",
        "cashapp_url": cashapp_link(cashapp, listing.price) if cashapp else "",
    }


@login_required
@require_POST
def listing_buy(request, listing_id):
    with transaction.atomic():
        # Lock the row so two people can't buy the same item at once
        listing = get_object_or_404(Listing.objects.select_for_update(), id=listing_id)
        if (
            listing.seller_id != request.user.id
            and listing.status == Listing.AVAILABLE
            and not Block.exists_between(request.user, listing.seller_id)
        ):
            listing.status = Listing.RESERVED
            listing.buyer = request.user
            listing.reserved_at = timezone.now()
            listing.save(update_fields=["status", "buyer", "reserved_at"])
    return redirect("listing_detail", listing_id=listing_id)


@login_required
@require_POST
def listing_cancel(request, listing_id):
    """The buyer backs out before the seller confirms. The item goes back up."""
    with transaction.atomic():
        listing = get_object_or_404(
            Listing.objects.select_for_update(),
            id=listing_id, buyer=request.user, status=Listing.RESERVED,
        )
        _release(listing, request.user)
    return redirect("listing_detail", listing_id=listing_id)


@login_required
@require_POST
def listing_manage(request, listing_id):
    """The seller confirms the sale once they've been paid, or releases the buyer."""
    action = request.POST.get("action")
    with transaction.atomic():
        listing = get_object_or_404(
            Listing.objects.select_for_update(),
            id=listing_id, seller=request.user, status=Listing.RESERVED,
        )
        if action == "sold":
            listing.status = Listing.SOLD
            listing.sold_at = timezone.now()
            listing.save(update_fields=["status", "sold_at"])
        elif action == "release":
            _release(listing, request.user)
        else:
            raise Http404
    return redirect("listing_detail", listing_id=listing_id)


def _release(listing, changed_by):
    """Put the item back up for sale. changed_by tells the notifications app
    who did it, so it can tell the other person."""
    listing._changed_by = changed_by
    listing.status = Listing.AVAILABLE
    listing.buyer = None
    listing.reserved_at = None
    listing.save(update_fields=["status", "buyer", "reserved_at"])


@login_required
@require_POST
def listing_delete(request, listing_id):
    """Only the seller can take a listing down. Sold ones stay as a record for the buyer."""
    listing = get_object_or_404(
        Listing.objects.exclude(status=Listing.SOLD), id=listing_id, seller=request.user
    )
    photo = listing.photo.name if listing.photo else ""
    listing.delete()
    if photo:
        transaction.on_commit(lambda: listing.photo.storage.delete(photo))
    return redirect("profile")


@login_required
def listing_photo(request, listing_id):
    # Photos are private: only signed-in students can see them
    listing = get_object_or_404(Listing, id=listing_id)
    if not listing.photo:
        raise Http404("This listing has no photo.")
    content_type = mimetypes.guess_type(listing.photo.name)[0] or "application/octet-stream"
    try:
        return FileResponse(listing.photo.open("rb"), content_type=content_type)
    except FileNotFoundError:
        raise Http404("This listing has no photo.")