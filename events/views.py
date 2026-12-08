import mimetypes
from datetime import date, timedelta
from urllib.parse import urlencode

from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Count, Max, Q
from django.http import FileResponse, Http404, JsonResponse
from django.shortcuts import render, redirect, get_object_or_404
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST

from connections.models import ConnectionRequest
from safety.models import Block

from notifications.models import Notification
from notifications.utils import notify

from .forms import EventForm, EventLogisticsForm, RsvpForm
from .models import Event, Payment, Rsvp, Tag
from .payments import can_mark, payers_for, payment_context

TYPE_FILTERS = {
    "all": None,
    "social": Event.SOCIAL,
    "request": Event.REQUEST,
    "rideshare": Event.RIDESHARE,
}
TYPE_LABELS = {
    "all": "All",
    "social": "Events",
    "request": "Ride Requests",
    "rideshare": "Rideshares",
}

MY_EVENT_FILTERS = {
    "all": "All events",
    "created": "Created by me",
    "going": "I'm going",
    "waitlisted": "Waitlisted",
}

DATE_FILTERS = {
    "upcoming": "Upcoming",
    "today": "Today",
    "week": "This week",
    "past": "Past",
    "all": "All dates",
}
# "All dates" is reachable from the date menu and the clear link, not as a main option
MAIN_DATE_FILTERS = ["upcoming", "today", "week", "past"]
VISIBLE_TAGS = 4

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


def _parse_date(value):
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def _short(d):
    return f"{d:%b} {d.day}"


def events(request):
    today = timezone.localdate()

    mine = request.GET.get("mine", "all")
    if mine not in MY_EVENT_FILTERS or not request.user.is_authenticated:
        mine = "all"

    type_key = request.GET.get("type", DEFAULT_TYPE)
    if type_key not in TYPE_FILTERS:
        type_key = DEFAULT_TYPE

    when = request.GET.get("when", DEFAULT_WHEN)
    if when not in DATE_FILTERS:
        when = DEFAULT_WHEN

    # Several tags can be selected; an event must have all of them
    tags = []
    for raw in request.GET.getlist("tag"):
        name = " ".join(raw.lower().split())
        if name and name not in tags:
            tags.append(name)
    q = request.GET.get("q", "").strip()

    # A custom range replaces the Upcoming/Today/This week/Past choice
    start = _parse_date(request.GET.get("start", ""))
    end = _parse_date(request.GET.get("end", ""))
    if start and end and end < start:
        start, end = end, start
    custom = bool(start or end)

    qs = _with_counts(Event.objects.select_related("club").prefetch_related("tags", "rsvps__user"))
    if mine == "created":
        qs = qs.filter(creator=request.user)
    elif mine in ("going", "waitlisted"):
        status = Rsvp.GOING if mine == "going" else Rsvp.WAITLIST
        my_event_ids = Rsvp.objects.filter(
            user=request.user,
            status=status,
        ).values_list("event_id", flat=True)
        qs = qs.filter(id__in=my_event_ids)

    if TYPE_FILTERS[type_key]:
        qs = qs.filter(event_type=TYPE_FILTERS[type_key])
    if custom:
        if start:
            qs = qs.filter(date__gte=start)
        if end:
            qs = qs.filter(date__lte=end)
    else:
        qs = qs.filter(_date_q(when, today))
    for name in tags:
        qs = qs.filter(tags__name=name)
    if q:
        qs = qs.filter(
            Q(title__icontains=q)
            | Q(description__icontains=q)
            | Q(location__icontains=q)
            | Q(origin__icontains=q)
            | Q(destination__icontains=q)
            | Q(tags__name__icontains=q)
        )
    qs = qs.exclude(creator_id__in=Block.hidden_ids(request.user))
    results = list(qs.distinct().order_by("date", "time"))

    # Current filters, so each control keeps the others
    current = {
        "mine": mine,
        "type": type_key,
        "when": when,
        "tag": tags,
        "q": q,
        "start": start.isoformat() if start else "",
        "end": end.isoformat() if end else "",
    }
    defaults = {
        "mine": "all",
        "type": DEFAULT_TYPE,
        "when": DEFAULT_WHEN,
        "tag": [],
        "q": "",
        "start": "",
        "end": "",
    }

    def pairs(**changes):
        params = {**current, **changes}
        out = []
        for key, value in params.items():
            if value == defaults[key]:
                continue
            for item in (value if isinstance(value, list) else [value]):
                out.append((key, item))
        return out

    def url_with(**changes):
        params = pairs(**changes)
        return "?" + urlencode(params) if params else reverse("events")

    def toggle(name):
        return [t for t in tags if t != name] if name in tags else tags + [name]

    # Most-used tags first. The first few show; the rest sit behind "More tags"
    popular = list(
        Tag.objects.filter(events__isnull=False)
        .annotate(n=Count("events", distinct=True))
        .order_by("-n", "name")
    )
    shown = [t for i, t in enumerate(popular) if i < VISIBLE_TAGS or t.name in tags]
    more = [t for t in popular if t not in shown]

    def tag_chip(t):
        return {"label": t.name, "url": url_with(tag=toggle(t.name)), "active": t.name in tags}

    # Active-filter pills, each with a link that removes just that filter
    active = []
    if q:
        active.append({"label": f"“{q}”", "remove": url_with(q="")})
    for name in tags:
        active.append({"label": name, "remove": url_with(tag=toggle(name))})
    if custom:
        label = (
            f"{_short(start)} – {_short(end)}" if start and end
            else f"From {_short(start)}" if start else f"Until {_short(end)}"
        )
        active.append({"label": label, "remove": url_with(start="", end="")})
    elif when != DEFAULT_WHEN:
        active.append({"label": DATE_FILTERS[when], "remove": url_with(when=DEFAULT_WHEN)})

    when_label = "Custom dates" if custom else DATE_FILTERS[when]
    heading = when_label if type_key == DEFAULT_TYPE else f"{when_label} · {TYPE_LABELS[type_key]}"

    if mine != "all":
        heading = f"{MY_EVENT_FILTERS[mine]} · {heading}"

    return render(
        request,
        "events/events.html",
        {
            "events": results,
            "result_count": len(results),
            "heading": heading,
            "active_filters": active,
            "my_event_chips": [
                {
                    "label": label,
                    "url": url_with(mine=key),
                    "active": key == mine,
                }
                for key, label in MY_EVENT_FILTERS.items()
            ],
            "type_chips": [
                {"label": TYPE_LABELS[k], "url": url_with(type=k), "active": k == type_key}
                for k in TYPE_FILTERS
            ],
            "date_chips": [
                {"label": DATE_FILTERS[k], "url": url_with(when=k, start="", end=""),
                 "active": k == when and not custom}
                for k in MAIN_DATE_FILTERS
            ],
            "all_dates_url": url_with(when="all", start="", end=""),
            "custom_range": custom,
            "start": current["start"],
            "end": current["end"],
            "tag_chips": [tag_chip(t) for t in shown],
            "more_tag_chips": [tag_chip(t) for t in more],
            # Every filter except the search box rides along with a new search
            "hidden_params": [(k, v) for k, v in pairs(q="")],
            "range_hidden": pairs(start="", end="", when=DEFAULT_WHEN),
            "q": q,
            "tag": tags,
            "has_filters": bool(
                mine != "all" or q or tags or custom
                or type_key != DEFAULT_TYPE or when != DEFAULT_WHEN
            ),
            "clear_url": reverse("events"),
            "clear_filters_url": url_with(
                mine="all", q="", tag=[],
                when=DEFAULT_WHEN, start="", end="",
            ),
        }
    )


@login_required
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


@login_required
@require_http_methods(["GET", "POST"])
@transaction.atomic
def edit_event(request, event_id):
    events = Event.objects.filter(creator=request.user)
    if request.method == "POST":
        events = events.select_for_update()
    event = get_object_or_404(events, pk=event_id)
    form = EventLogisticsForm(request.POST if request.method == "POST" else None, instance=event)
    if request.method == "POST" and form.is_valid():
        if form.has_changed():
            event.save(update_fields=form.changed_data)
            labels = ", ".join(str(form[name].label).lower() for name in form.changed_data)
            link = reverse("event_detail", args=[event.pk])
            for rsvp in event.rsvps.select_related("user"):
                notify(rsvp.user, Notification.Kind.EVENT_UPDATED,
                       f"{event.title}: updated {labels}.", link=link, actor=request.user)
        return redirect("event_detail", event_id=event.pk)
    return render(request, "events/edit_event.html", {"event": event, "form": form})


def event_detail(request, event_id):

    event = get_object_or_404(
        _with_counts(Event.objects.select_related("club").prefetch_related("tags", "rsvps__user")),
        id=event_id,
    )
    if event.creator_id in Block.hidden_ids(request.user):
        raise Http404

    rsvps = list(event.rsvps.select_related("user").order_by("created_at", "id"))
    my_rsvp = None
    connections_going = []
    if request.user.is_authenticated:
        my_rsvp = next((r for r in rsvps if r.user_id == request.user.id), None)
        connections = ConnectionRequest.objects.filter(
            Q(from_user=request.user) | Q(to_user=request.user),
            status=ConnectionRequest.Status.ACCEPTED,
        )
        connected_ids = set()
        for from_id, to_id in connections.values_list("from_user_id", "to_user_id"):
            connected_ids.add(to_id if from_id == request.user.id else from_id)
        connections_going = [
            r.user for r in rsvps
            if r.status == Rsvp.GOING and r.user_id in connected_ids and r.user.is_active
        ]

    return render(
        request,
        "events/events_detail.html",
        {
            "event": event,
            "going_rsvps": [r for r in rsvps if r.status == Rsvp.GOING],
            "waitlist_rsvps": [r for r in rsvps if r.status == Rsvp.WAITLIST],
            "my_rsvp": my_rsvp,
            "connections_going": connections_going,
            "is_full": event.is_full,
            "payment": payment_context(event, rsvps, request.user),
        }
    )


def events_version(request):
    """A token that changes whenever an event or RSVP is added, removed or moved off the waitlist.

    Pages poll this and reload when it changes, so everyone sees the same events."""
    rsvps = Rsvp.objects.aggregate(
        total=Count("id"), going=Count("id", filter=Q(status=Rsvp.GOING)), newest=Max("id")
    )
    events = Event.objects.aggregate(total=Count("id"), newest=Max("id"))
    payments = Payment.objects.aggregate(total=Count("id"), newest=Max("id"))
    token = "-".join(
        str(v or 0) for v in (events["total"], events["newest"], rsvps["total"], rsvps["going"], rsvps["newest"],
                  payments["total"], payments["newest"])
    )
    return JsonResponse({"version": token})


@login_required
@require_POST
def event_paid(request, event_id):
    """Mark a rider's share as paid, or undo it. Riders mark themselves; the person being
    paid can mark any rider (for example, someone who paid in cash)."""
    event = get_object_or_404(Event.objects.prefetch_related("rsvps__user"), id=event_id)
    if not event.has_payments:
        raise Http404
    me = request.user
    payee = event.payee
    payer_ids = {u.id for u in payers_for(event, list(event.rsvps.all()), payee)}
    try:
        payer_id = int(request.POST.get("payer") or me.id)
    except ValueError:
        raise Http404
    if not can_mark(me, payee, payer_ids, payer_id):
        raise Http404

    if request.POST.get("action") == "unpaid":
        Payment.objects.filter(event=event, payer_id=payer_id).delete()
    else:
        Payment.objects.get_or_create(event=event, payer_id=payer_id, defaults={"marked_by": me})
    return redirect("event_detail", event_id=event.id)


@login_required
@require_POST
def event_delete(request, event_id):
    """Only the person who posted an event can remove it."""
    event = get_object_or_404(Event, id=event_id, creator=request.user)
    event.delete()
    return redirect("events")


@login_required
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


@login_required
@require_POST
def event_rsvp(request, event_id):
    form = RsvpForm(request.POST)
    if not form.is_valid():
        return redirect("event_detail", event_id=event_id)

    with transaction.atomic():
        # Lock the event row so two people can't take the last spot at once
        event = get_object_or_404(Event.objects.select_for_update(), id=event_id)
        if Block.exists_between(request.user, event.creator_id):
            raise Http404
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
