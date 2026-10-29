import mimetypes
from datetime import timedelta
from urllib.parse import urlencode

from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Count, Q
from django.http import FileResponse, Http404
from django.shortcuts import render, redirect, get_object_or_404
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from .forms import EventForm, RsvpForm
from .models import Event, Rsvp, Tag

TYPE_FILTERS = {
    "all": None,
    "social": Event.SOCIAL,
    "request": Event.REQUEST,
    "rideshare": Event.RIDESHARE,
}
TYPE_LABELS = {
    "all": "All",
    "social": "Social Events",
    "request": "Ride Requests",
    "rideshare": "Rideshare Requests",
}

DATE_FILTERS = {
    "upcoming": "Upcoming",
    "today": "Today",
    "week": "This week",
    "past": "Past",
    "all": "All dates",
}

DEFAULT_TYPE = "all"
DEFAULT_WHEN = "upcoming"


def _date_q(key, today):
    if key == "today":
        return Q(date=today)
    if key == "week":
        # Today through Sunday
        return Q(date__range=(today, today + timedelta(days=6 - today.weekday())))
    if key == "upcoming":
        return Q(date__gte=today)
    if key == "past":
        return Q(date__lt=today)
    return Q()


def _with_counts(queryset):
    return queryset.annotate(
        going=Count("rsvps", filter=Q(rsvps__status=Rsvp.GOING), distinct=True),
        waitlisted=Count("rsvps", filter=Q(rsvps__status=Rsvp.WAITLIST), distinct=True),
    )


def events(request):
    today = timezone.localdate()

    type_key = request.GET.get("type", DEFAULT_TYPE)
    if type_key not in TYPE_FILTERS:
        type_key = DEFAULT_TYPE

    when = request.GET.get("when", DEFAULT_WHEN)
    if when not in DATE_FILTERS:
        when = DEFAULT_WHEN

    tag = " ".join(request.GET.get("tag", "").lower().split())
    q = request.GET.get("q", "").strip()

    qs = _with_counts(Event.objects.select_related("club").prefetch_related("tags"))
    if TYPE_FILTERS[type_key]:
        qs = qs.filter(event_type=TYPE_FILTERS[type_key])
    qs = qs.filter(_date_q(when, today))
    if tag:
        qs = qs.filter(tags__name=tag)
    if q:
        qs = qs.filter(
            Q(title__icontains=q)
            | Q(description__icontains=q)
            | Q(location__icontains=q)
            | Q(origin__icontains=q)
            | Q(destination__icontains=q)
            | Q(tags__name__icontains=q)
        )
    qs = qs.distinct().order_by("date", "time")

    # Current filters, so each chip keeps the others
    current = {"type": type_key, "when": when, "tag": tag, "q": q}
    defaults = {"type": DEFAULT_TYPE, "when": DEFAULT_WHEN, "tag": "", "q": ""}

    def url_with(**changes):
        params = {**current, **changes}
        params = {k: v for k, v in params.items() if v and v != defaults[k]}
        return "?" + urlencode(params) if params else reverse("events")

    active_tags = Tag.objects.filter(events__isnull=False).distinct()

    return render(
        request,
        "events/events.html",
        {
            "events": qs,
            "type_chips": [
                {"label": TYPE_LABELS[k], "url": url_with(type=k), "active": k == type_key}
                for k in TYPE_FILTERS
            ],
            "date_chips": [
                {"label": label, "url": url_with(when=k), "active": k == when}
                for k, label in DATE_FILTERS.items()
            ],
            "tag_chips": [
                {"label": t.name, "url": url_with(tag=t.name), "active": t.name == tag}
                for t in active_tags
            ],
            "hidden_params": {k: v for k, v in current.items() if v and k != "q" and v != defaults[k]},
            "q": q,
            "tag": tag,
            "has_filters": bool(q or tag or type_key != DEFAULT_TYPE or when != DEFAULT_WHEN),
            "clear_url": reverse("events"),
        }
    )


@login_required(login_url="account_login")
def create_event(request):

    if request.method == "POST":

        form = EventForm(request.POST, request.FILES, user=request.user)

        if form.is_valid():

            event = form.save(commit=False)

            event.creator = request.user

            event.save()

            form.save_tags(event)

            return redirect("event_detail", event_id=event.id)

    else:

        initial = {"event_type": Event.RIDESHARE} if request.GET.get("type") == "rideshare" else {}
        form = EventForm(user=request.user, initial=initial)

    return render(
        request,
        "events/create_event.html",
        {"form": form}
    )


def event_detail(request, event_id):

    event = get_object_or_404(
        _with_counts(Event.objects.select_related("club").prefetch_related("tags")),
        id=event_id,
    )

    rsvps = list(event.rsvps.select_related("user").order_by("created_at", "id"))
    my_rsvp = None
    if request.user.is_authenticated:
        my_rsvp = next((r for r in rsvps if r.user_id == request.user.id), None)

    return render(
        request,
        "events/events_detail.html",
        {
            "event": event,
            "going_rsvps": [r for r in rsvps if r.status == Rsvp.GOING],
            "waitlist_rsvps": [r for r in rsvps if r.status == Rsvp.WAITLIST],
            "my_rsvp": my_rsvp,
            "is_full": event.capacity is not None and event.going >= event.capacity,
        }
    )


@login_required(login_url="account_login")
def event_photo(request, event_id):
    # Photos are private: only signed-in students can see them
    event = get_object_or_404(Event, id=event_id)
    if not event.photo:
        raise Http404("This event has no photo.")
    content_type = mimetypes.guess_type(event.photo.name)[0] or "application/octet-stream"
    return FileResponse(event.photo.open("rb"), content_type=content_type)


def _promote_from_waitlist(event):
    """Move people up in the order they joined until the event is full again."""
    while event.has_room():
        next_up = (
            event.rsvps.filter(status=Rsvp.WAITLIST)
            .order_by("created_at", "id")
            .first()
        )
        if next_up is None:
            break
        next_up.status = Rsvp.GOING
        next_up.save(update_fields=["status"])


@login_required(login_url="account_login")
@require_POST
def event_rsvp(request, event_id):
    form = RsvpForm(request.POST)
    if not form.is_valid():
        return redirect("event_detail", event_id=event_id)

    with transaction.atomic():
        # Lock the event row so two people can't take the last spot at once
        event = get_object_or_404(Event.objects.select_for_update(), id=event_id)
        rsvp = Rsvp.objects.filter(event=event, user=request.user).first()

        if form.cleaned_data["action"] == "leave":
            if rsvp:
                was_going = rsvp.status == Rsvp.GOING
                rsvp.delete()
                if was_going:
                    _promote_from_waitlist(event)
        else:
            seats = form.cleaned_data["seats_offered"] if event.accepts_driver_offers else 0
            if rsvp and rsvp.status == Rsvp.GOING:
                # Already going: just update seats
                rsvp.seats_offered = seats
                rsvp.save(update_fields=["seats_offered"])
            else:
                status = Rsvp.GOING if event.has_room() else Rsvp.WAITLIST
                Rsvp.objects.update_or_create(
                    event=event,
                    user=request.user,
                    defaults={"seats_offered": seats, "status": status},
                )

    return redirect("event_detail", event_id=event_id)
