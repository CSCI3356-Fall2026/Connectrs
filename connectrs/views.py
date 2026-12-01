from django.shortcuts import render, redirect
from django.contrib.auth.decorators import login_required
from profiles.models import Profile
from profiles.forms import ProfileForm
from django.http import FileResponse, Http404
from django.db import transaction
from datetime import timedelta

from django.db.models import Count, Min, Q
from django.db.models.functions import Lower
from django.utils import timezone

from connections.models import ConnectionRequest, Message
from connections.views import feed_items
from clubs.models import ClubInvite, ClubMembership
from events.models import Event, Rsvp

from marketplace.models import Listing

# can be replaced with database later
RIDE_TYPES = [Event.REQUEST, Event.RIDESHARE]


def popular_routes(today, limit=4):
    """The destinations with the most rides posted in the last 30 days or coming up."""
    return (
        Event.objects.filter(event_type__in=RIDE_TYPES, date__gte=today - timedelta(days=30))
        .exclude(destination="")
        .annotate(dest=Lower("destination"))
        .values("dest")
        .annotate(rides=Count("id"), price=Min("price_per_person"), name=Min("destination"))
        .order_by("-rides", "dest")[:limit]
    )


def dashboard(me, today):
    """The signed-in student's own corner of the home page."""
    my_events = list(
        Event.objects.filter(Q(creator=me) | Q(rsvps__user=me), date__gte=today)
        .distinct()
        .order_by("date", "time")[:3]
    )
    statuses = dict(
        Rsvp.objects.filter(user=me, event__in=my_events).values_list("event_id", "status")
    )
    for event in my_events:
        if event.creator_id == me.id:
            event.my_role = "Hosting"
        elif statuses.get(event.id) == Rsvp.WAITLIST:
            event.my_role = "Waitlist"
        else:
            event.my_role = "Going"

    return {
        "my_events": my_events,
        "activity": feed_items(me, 5),
        "pending_requests": ConnectionRequest.objects.filter(
            to_user=me, status=ConnectionRequest.Status.PENDING
        ).count(),
        "unread_messages": Message.objects.filter(recipient=me, read_at__isnull=True).count(),
    }


def home(request):
    if request.user.is_authenticated and not Profile.objects.filter(user=request.user).exists():
        return redirect('profile')

    now = timezone.localtime()
    today = now.date()
    # Events earlier today have already happened
    upcoming = Event.objects.filter(Q(date__gt=today) | Q(date=today, time__gte=now.time()))

    context = {
        "steps": STEPS,
        "faqs": FAQS,
        "show_landing": not request.user.is_authenticated,
        "stats": {
            "rides_this_week": upcoming.filter(
                event_type__in=RIDE_TYPES, date__lte=today + timedelta(days=6)
            ).count(),
            "upcoming_events": upcoming.count(),
            "students": Profile.objects.filter(user__is_active=True).count(),
        },
        "routes": popular_routes(today),
        "soon": (
            upcoming.select_related("club")
            .annotate(going=Count("rsvps", filter=Q(rsvps__status=Rsvp.GOING)))
            .order_by("date", "time")[:4]
        ),
    }
    if request.user.is_authenticated:
        context.update(dashboard(request.user, today))

    return render(request, "home.html", context)

#homepage steps
STEPS = [
    {"title": "Choose your route", "text": "Tell us where you're going and when."},
    {"title": "Meet your match",   "text": "See BC students who are going the same way."},
    {"title": "Share the ride",    "text": "Confirm, connect, and split cost of the trip."},
]

# for faqs page
FAQS = [
    {"q": "Who can use Connectrs?",
     "a": "<strong>Only</strong> current Boston College students with a verified @bc.edu email."},
    {"q": "How do payments work?",
     "a": "Riders split the cost of the trip with the people they share the ride with."},
    {"q": "How are students verified?",
     "a": "Every account must be confirmed with a @bc.edu email address before it can post or join a ride."},
    {"q": "What if plans change?",
     "a": "Update or cancel your ride from your profile so your match can adjust."},
    {"q": "Can I choose who rides with me?",
     "a": "Yes. You can review the students who are going your way before you confirm."},
]

@login_required(login_url='account_login')
def profile(request):
    student_profile = Profile.objects.filter(user=request.user).first()
    form = ProfileForm(
        request.POST if request.method == 'POST' else None,
        request.FILES if request.method == 'POST' else None,
        instance=student_profile,
    )
    old_photo = student_profile.photo.name if student_profile else ''
    if request.method == 'POST' and form.is_valid():
        first_setup = student_profile is None
        student_profile = form.save(commit=False)
        student_profile.user = request.user
        if form.cleaned_data['remove_photo']:
            student_profile.photo = ''
        student_profile.save()
        form.save_tags(student_profile)
        if old_photo and old_photo != student_profile.photo.name:
            transaction.on_commit(lambda: student_profile.photo.storage.delete(old_photo))
        return redirect('home' if first_setup else 'profile')
    return render(request, "profile.html", {
        'student_profile': student_profile,
        'form': form,
        'managed_clubs': request.user.managed_clubs.order_by('name'),
        'club_invites': ClubInvite.objects.filter(
            invited_user=request.user, club__status='ACTIVE',
        ).select_related('club', 'invited_by').order_by('club__name'),
        # Clubs joined as a member, leaving out clubs they run (already listed above)
        'member_clubs': ClubMembership.objects.filter(
            user=request.user, status=ClubMembership.MEMBER,
        ).exclude(club__managers=request.user).select_related('club').order_by('club__name'),
        # Everything user listed, plus user is buying
        'my_listings': Listing.objects.filter(seller=request.user).select_related('buyer'),
        'my_purchases': Listing.objects.filter(
            buyer=request.user, status=Listing.RESERVED
        ).select_related('seller'),
    })


@login_required(login_url='account_login')
def profile_photo(request):
    student = Profile.objects.filter(user=request.user).first()
    if not student or not student.photo:
        raise Http404
    try:
        response = FileResponse(student.photo.open('rb'))
    except FileNotFoundError:
        raise Http404
    response['Cache-Control'] = 'private, no-store'
    return response
