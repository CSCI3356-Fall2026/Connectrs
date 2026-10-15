from django.contrib.auth.decorators import login_required
from django.shortcuts import render, redirect, get_object_or_404
from django.views.decorators.http import require_POST

from .forms import EventForm, RsvpForm
from .models import Event, Rsvp

# Filter key -> event type it shows ("all" shows everything)
FILTERS = {
    "all": None,
    "social": Event.SOCIAL,
    "request": Event.REQUEST,
    "rideshare": Event.RIDESHARE,
}


def events(request):
    active = request.GET.get("type", "all")
    if active not in FILTERS:
        active = "all"

    events = Event.objects.select_related("creator").prefetch_related("rsvps")
    if FILTERS[active]:
        events = events.filter(event_type=FILTERS[active])

    return render(
        request,
        "events/events.html",
        {
            "events": events,
            "active_filter": active,
        }
    )


@login_required(login_url="account_login")
def create_event(request):

    if request.method == "POST":

        form = EventForm(request.POST)

        if form.is_valid():

            event = form.save(commit=False)

            event.creator = request.user

            event.save()

            return redirect("event_detail", event_id=event.id)

    else:

        form = EventForm()

    return render(
        request,
        "events/create_event.html",
        {"form": form}
    )


def event_detail(request, event_id):

    event = get_object_or_404(
        Event.objects.select_related("creator"),
        id=event_id,
    )

    rsvps = event.rsvps.select_related("user")
    my_rsvp = None
    if request.user.is_authenticated:
        my_rsvp = rsvps.filter(user=request.user).first()

    return render(
        request,
        "events/events_detail.html",
        {
            "event": event,
            "attendees": rsvps,
            "attendee_count": rsvps.count(),
            "my_rsvp": my_rsvp,
        }
    )


@login_required(login_url="account_login")
@require_POST
def event_rsvp(request, event_id):

    event = get_object_or_404(Event, id=event_id)
    form = RsvpForm(request.POST)

    if form.is_valid():
        if form.cleaned_data["action"] == "leave":
            Rsvp.objects.filter(event=event, user=request.user).delete()
        else:
            seats = form.cleaned_data["seats_offered"] if event.accepts_driver_offers else 0
            Rsvp.objects.update_or_create(
                event=event,
                user=request.user,
                defaults={"seats_offered": seats},
            )

    return redirect("event_detail", event_id=event.id)
