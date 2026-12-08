"""Fill one real account with demo data, for use on the live site.

Sign in on the live site with your bc.edu account once first, so the account exists.

    python manage.py seed_my_demo --email you@bc.edu --confirm
    python manage.py seed_my_demo --email you@bc.edu --reset --confirm

It creates fake students (usernames start with demo_, and they have no usable
password, so nobody can sign in as them) and gives your account friend requests,
chats, clubs you manage, events you host and attend, and marketplace listings.

Everything it creates is marked "demo": fake students use demo_ usernames, clubs
start with "Demo ", and events and listings start with "Demo: ". --reset removes
only those. It never changes your real profile fields and never touches anyone
else's data.
"""
from datetime import time, timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from clubs.models import Club, ClubInvite, ClubMembership, ClubRequest
from connections.models import ConnectionRequest, Message
from events.models import Event, EventMessage, Payment, Rsvp, Tag
from marketplace.models import Listing
from notifications.models import Notification
from notifications.utils import notify
from profiles.models import Interest, Profile

# username, first, last, class year, major, bio, interests
FAKE_STUDENTS = [
    ("demo_maya", "Maya", "Chen", 2027, "Computer Science",
     "Trying to make it to every club fair.", ["coding", "gaming"]),
    ("demo_chris", "Chris", "Walsh", 2028, "Finance",
     "Always down for a pickup game.", ["basketball", "fitness"]),
    ("demo_nina", "Nina", "Patel", 2026, "Biology",
     "Hiking every weekend I can.", ["hiking", "camping", "nature"]),
    ("demo_leo", "Leo", "Garcia", 2029, "Political Science",
     "Looking for people to watch films with.", ["movies", "books & reading"]),
    ("demo_grace", "Grace", "Kim", 2027, "Nursing",
     "Has a car on campus most weekends.", ["traveling", "volunteering"]),
    ("demo_owen", "Owen", "Murphy", 2028, "Economics",
     "Commuting from Newton. Happy to split rides.", ["running", "cooking"]),
    ("demo_zoe", "Zoe", "Adams", 2027, "Art History",
     "Coffee first, questions second.", ["coffee", "art"]),
    ("demo_ben", "Ben", "Turner", 2026, "Chemistry",
     "Board games on Thursdays.", ["board games", "chess"]),
]

class Command(BaseCommand):
    help = "Fill one real account with demo friends, chats, clubs, events and listings."

    def add_arguments(self, parser):
        parser.add_argument("--email", required=True, help="The bc.edu email you signed in with.")
        parser.add_argument("--reset", action="store_true", help="Remove earlier demo data first.")
        parser.add_argument("--confirm", action="store_true", help="Required. Confirms you want to write data.")

    def handle(self, *args, **options):
        if not options["confirm"]:
            raise CommandError("Add --confirm to write the demo data.")

        try:
            me = User.objects.get(email__iexact=options["email"])
        except User.DoesNotExist:
            raise CommandError(
                "No account with that email yet. Sign in on the live site with it first, then run this again."
            )

        with transaction.atomic():
            if options["reset"]:
                self.reset(me)
            fake = self.create_students()
            self.ensure_profile(me)
            self.create_connections(me, fake)
            self.create_clubs(me, fake)
            self.create_events(me, fake)
            self.create_listings(me, fake)
            self.create_notifications(me, fake)

        self.stdout.write(self.style.SUCCESS(f"Demo data is ready on {me.email}."))
        self.stdout.write("Check: friend requests, messages, the Demo clubs you manage, your events, and listings.")

    def reset(self, me):
        Notification.objects.filter(actor__username__startswith="demo_").delete()
        Club.objects.filter(name__startswith="Demo ").delete()
        ClubRequest.objects.filter(requester=me, club_name__startswith="Demo ").delete()
        Event.objects.filter(title__startswith="Demo: ").delete()
        Listing.objects.filter(title__startswith="Demo: ").delete()
        # Deleting the fake students also deletes their connections, messages, RSVPs and memberships.
        User.objects.filter(username__startswith="demo_").delete()

    def create_students(self):
        fake = {}
        for username, first, last, year, major, bio, interests in FAKE_STUDENTS:
            user = User.objects.create(
                username=username,
                email=f"{username}@demo.connectrs.local",
                first_name=first,
                last_name=last,
            )
            user.set_unusable_password()
            user.save()
            profile = Profile.objects.create(
                user=user, class_year=year, major=major, bio=bio, conversation_level=3,
            )
            profile.interests.set(
                list(Interest.objects.filter(category=Interest.INTEREST, name__in=interests))
            )
            fake[username] = user
        return fake

    def ensure_profile(self, me):
        # Only fills in a profile that doesn't exist yet. Never changes an existing one.
        Profile.objects.get_or_create(
            user=me, defaults={"class_year": 2027, "major": "Undeclared", "conversation_level": 3},
        )

    def create_connections(self, me, f):
        now = timezone.now()
        A, P = ConnectionRequest.Status.ACCEPTED, ConnectionRequest.Status.PENDING

        # Friends you already have
        ConnectionRequest.objects.create(from_user=f["demo_maya"], to_user=me, status=A,
                                         created_at=now - timedelta(days=9), responded_at=now - timedelta(days=8))
        ConnectionRequest.objects.create(from_user=f["demo_nina"], to_user=me, status=A,
                                         created_at=now - timedelta(days=6), responded_at=now - timedelta(days=5))
        ConnectionRequest.objects.create(from_user=me, to_user=f["demo_grace"], status=A,
                                         created_at=now - timedelta(days=4), responded_at=now - timedelta(days=3))
        ConnectionRequest.objects.create(from_user=f["demo_zoe"], to_user=me, status=A,
                                         created_at=now - timedelta(days=2), responded_at=now - timedelta(days=1))

        # Friend requests waiting for you to accept or decline
        ConnectionRequest.objects.create(from_user=f["demo_chris"], to_user=me, status=P,
                                         created_at=now - timedelta(hours=3))
        ConnectionRequest.objects.create(from_user=f["demo_leo"], to_user=me, status=P,
                                         created_at=now - timedelta(minutes=40))

        # Your request waiting on someone else
        ConnectionRequest.objects.create(from_user=me, to_user=f["demo_ben"], status=P,
                                         created_at=now - timedelta(hours=1))

        # Chats. The read_at timestamps decide what counts as unread for you.
        def chat(a, b, lines):
            for i, (sender, body, minutes_ago, read) in enumerate(lines):
                Message.objects.create(
                    sender=sender, recipient=b if sender == a else a, body=body,
                    created_at=now - timedelta(minutes=minutes_ago),
                    read_at=now - timedelta(minutes=max(minutes_ago - 5, 0)) if read else None,
                )

        chat(f["demo_maya"], me, [
            (f["demo_maya"], "Are you going to the club fair on Thursday?", 1440, True),
            (me, "Yes! Want to walk over together?", 1420, True),
            (f["demo_maya"], "Yes. I'll meet you at Stokes at 4.", 1300, True),
        ])
        chat(f["demo_nina"], me, [
            (f["demo_nina"], "Are you still coming to the Blue Hills hike?", 360, True),
            (me, "I'll be there. Should I bring anything?", 340, True),
            (f["demo_nina"], "Just water and good shoes. I'll bring the trail mix.", 90, False),
        ])
        chat(f["demo_grace"], me, [
            (f["demo_grace"], "I can give you a ride to Logan on the 14th if you need one.", 200, True),
        ])
        chat(f["demo_zoe"], me, [
            (f["demo_zoe"], "Did you finish the reading for Monday?", 15, False),
        ])

    def create_clubs(self, me, f):
        now = timezone.now()

        # A club you manage, with members and join requests waiting for you
        outing = Club.objects.create(
            name="Demo Outing Club", status=Club.ACTIVE, join_policy=Club.REQUEST,
            bio="Weekend hikes, camping trips, and day outings around Boston.",
        )
        outing.managers.add(me)
        ClubMembership.objects.create(club=outing, user=f["demo_nina"], status=ClubMembership.MEMBER)
        ClubMembership.objects.create(club=outing, user=f["demo_owen"], status=ClubMembership.MEMBER)
        ClubMembership.objects.create(club=outing, user=f["demo_chris"], status=ClubMembership.REQUESTED)
        ClubMembership.objects.create(club=outing, user=f["demo_ben"], status=ClubMembership.REQUESTED)

        # A club you're a member of, with a co-manager invite waiting for you
        robotics = Club.objects.create(
            name="Demo Robotics Club", status=Club.ACTIVE, join_policy=Club.REQUEST,
            bio="Build night every Tuesday. Beginners welcome.",
        )
        robotics.managers.add(f["demo_maya"])
        ClubMembership.objects.create(club=robotics, user=me, status=ClubMembership.MEMBER)
        ClubMembership.objects.create(club=robotics, user=f["demo_leo"], status=ClubMembership.MEMBER)
        ClubInvite.objects.create(club=robotics, invited_user=me, invited_by=f["demo_maya"])

        # A club you asked to create, still waiting for the admin to approve it
        film = Club.objects.create(name="Demo Film Society", status=Club.PENDING, join_policy=Club.REQUEST)
        film.managers.add(me)
        ClubRequest.objects.create(
            requester=me, club_name=film.name, club=film,
            explanation="Monthly screenings and discussion for film students.",
        )

    def create_events(self, me, f):
        today = timezone.localdate()

        def day(offset):
            return today + timedelta(days=offset)

        def event(creator, rsvps=(), tags=(), **fields):
            e = Event.objects.create(creator=creator, **fields)
            e.tags.set([Tag.objects.get_or_create(name=t)[0] for t in tags])
            for user, status, seats in rsvps:
                Rsvp.objects.create(event=e, user=user, status=status, seats_offered=seats)
            return e

        G, W = Rsvp.GOING, Rsvp.WAITLIST

        # An event you host, with a full guest list, a waitlist, and a chat with unread messages
        pizza = event(
            me, title="Demo: Friday pizza night",
            description="Pizza in the Corcoran lounge. Bring a board game if you have one.",
            event_type=Event.SOCIAL, date=day(2), time=time(19, 0),
            location="Corcoran Commons lounge", ride_setting=Event.NO_RIDES, capacity=4,
            tags=["food", "free"],
            rsvps=[
                (f["demo_maya"], G, 0), (f["demo_chris"], G, 0),
                (f["demo_owen"], G, 0), (f["demo_zoe"], G, 0),
                (f["demo_ben"], W, 0),
            ],
        )
        for user, body, minutes_ago in [
            (f["demo_maya"], "Can I bring a friend?", 90),
            (me, "Yes, the more the better!", 80),
            (f["demo_chris"], "Pizza or tacos?", 20),
        ]:
            EventMessage.objects.create(
                event=pizza, author=user, body=body,
                created_at=timezone.now() - timedelta(minutes=minutes_ago),
            )

        # A ride you're offering, with one rider who already paid
        ride = event(
            me, title="Demo: Ride to Logan Thursday",
            description="Leaving campus at noon. Gas split three ways.",
            event_type=Event.REQUEST, date=day(6), time=time(12, 0),
            origin="Main Campus, Commonwealth Ave", destination="Logan Airport, Terminal B",
            ride_setting=Event.RIDE_PROVIDED, capacity=3, price_per_person=Decimal("12.00"),
            tags=["travel"],
            rsvps=[(f["demo_nina"], G, 0), (f["demo_owen"], G, 0)],
        )
        Payment.objects.create(event=ride, payer=f["demo_nina"], marked_by=me)

        # An event a student hosts that you're going to
        event(
            f["demo_maya"], title="Demo: Club fair follow-up",
            description="Meet the club leaders who signed up at the fair.",
            event_type=Event.SOCIAL, date=day(4), time=time(17, 30),
            location="Gasson 100", ride_setting=Event.NO_RIDES,
            tags=["club"], rsvps=[(me, G, 0), (f["demo_zoe"], G, 0)],
        )

        # A ride request from a student, so you can offer a ride
        event(
            f["demo_grace"], title="Demo: Need a ride to South Station",
            description="Catching the train home on Friday. Can leave after 3.",
            event_type=Event.REQUEST, date=day(5), time=time(15, 0),
            origin="Newton Campus", destination="South Station",
            ride_setting=Event.NO_RIDES, tags=["travel"],
        )

        # A past event you went to
        event(
            me, title="Demo: Pickup basketball",
            description="Casual 5s at the Plex. All skill levels.",
            event_type=Event.SOCIAL, date=day(-3), time=time(16, 0),
            location="Margot Connell Recreation Center", ride_setting=Event.NO_RIDES,
            tags=["sports"], rsvps=[(f["demo_chris"], G, 0), (f["demo_ben"], G, 0)],
        )

    def create_listings(self, me, f):
        now = timezone.now()

        # Something you're selling, still available
        Listing.objects.create(
            seller=me, title="Demo: Mini fridge",
            description="3.1 cu ft, fits under a dorm desk. Pickup on campus.",
            category=Listing.ELECTRONICS, condition=Listing.LIKE_NEW, price=Decimal("60.00"),
        )

        # Something you're selling that Maya has reserved, so you can mark it sold
        econ = Listing.objects.create(
            seller=me, title="Demo: Intro to Economics textbook",
            description="Mankiw, 9th edition. Light highlighting in the first few chapters.",
            category=Listing.TEXTBOOKS, condition=Listing.GOOD, price=Decimal("40.00"),
            status=Listing.RESERVED, buyer=f["demo_maya"], reserved_at=now,
        )

        # Something a student is selling, so you can reserve it
        Listing.objects.create(
            seller=f["demo_owen"], title="Demo: Desk chair",
            description="Office-style chair, lightly used. Newton pickup.",
            category=Listing.FURNITURE, condition=Listing.GOOD, price=Decimal("25.00"),
        )

    def create_notifications(self, me, f):
        notify(me, "connection_request", "Chris Walsh sent you a connection request.", actor=f["demo_chris"])
        notify(me, "connection_request", "Leo Garcia sent you a connection request.", actor=f["demo_leo"])
        notify(me, "message", "Nina Patel sent you a message.", actor=f["demo_nina"])
        notify(me, "message", "Zoe Adams sent you a message.", actor=f["demo_zoe"])
        notify(me, "rsvp", "Maya Chen RSVP'd to Demo: Club fair follow-up.", actor=f["demo_maya"])
        notify(me, "ride_claimed", "Nina Patel signed up for your ride to Logan.", actor=f["demo_nina"])
