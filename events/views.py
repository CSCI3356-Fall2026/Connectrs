from django.shortcuts import render, redirect, get_object_or_404
from .forms import EventForm
from .models import Event

def events(request):
    events = Event.objects.all()

    return render(
        request,
        "events/events.html",
        {"events": events}
    )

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

    event = get_object_or_404(Event, id=event_id)

    return render(
        request,
        "events/event_detail.html",
        {"event": event}
    )