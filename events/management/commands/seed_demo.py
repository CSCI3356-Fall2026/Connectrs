"""Fill your local database with sample accounts, clubs and events to try things out.

    python manage.py seed_demo

Every sample account uses the password in DEMO_PASSWORD. Run the command again
any time to put the sample data back to its starting state. It only removes the
sample accounts and clubs listed below, never anyone else's data.

    python manage.py seed_demo --remove   # take the sample data out
"""

from datetime import date, time, timedelta
from decimal import Decimal

from django.conf import settings
from django.contrib.auth.models import User
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from clubs.models import Club, ClubMembership, ClubRequest
from connections.models import ConnectionRequest, Message
from events.models import Event, EventMessage, Rsvp, Tag
from profiles.models import Interest, Profile

from marketplace.models import Listing

DEMO_PASSWORD = "connectrs123"

# username: (first, last, class year, major, second major, bio,
#            interests, music vibe, conversation level 1-5, needs luggage space)
USERS = {
    "admin": ("Ada", "Admin", 2027, "Computer Science", "", "Site admin for testing approvals.",
              [], None, 0, False),
    "alex": ("Alex", "Rivera", 2027, "Computer Science", "Mathematics",
             "Always down for a Late Night run or a pickup game.",
             ["coding", "basketball", "coffee", "gaming"], "rap", 4, False),
    "jordan": ("Jordan", "Lee", 2028, "Economics", "",
               "Commuting from Newton most days. Happy to split rides.",
               ["running", "traveling", "cooking"], "indie", 3, True),
    "priya": ("Priya", "Shah", 2026, "Biology", "Environmental Studies",
              "Outing Club ambassador. Ask me about hikes.",
              ["hiking", "camping", "photography", "nature"], "country", 5, False),
    "sam": ("Sam", "Okafor", 2027, "Philosophy", "",
            "Chess Club ambassador. I'll teach you the Sicilian.",
            ["chess", "board games", "books & reading"], "silent", 1, False),
    "taylor": ("Taylor", "Nguyen", 2029, "Film Studies", "",
               "Trying to start a film society on campus.",
               ["movies", "photography", "art"], "pop", 4, False),
    "morgan": ("Morgan", "Brooks", 2028, "Nursing", "",
               "Has a car on campus most weekends.",
               ["fitness", "music", "volunteering"], "pop", 2, False),
}

CLUBS = ["BC Outing Club", "Chess Club", "Film Society"]


class Command(BaseCommand):
    help = "Create sample accounts, clubs and events in your local database."

    def add_arguments(self, parser):
        parser.add_argument(
            "--remove",
            action="store_true",
            help="Remove the sample data and don't create it again.",
        )

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("seed_demo only runs with DEBUG on, so it can't touch a real database.")

        with transaction.atomic():
            self.remove()
            if options["remove"]:
                self.stdout.write(self.style.SUCCESS("Sample data removed."))
                return
            users = self.create_users()
            clubs = self.create_clubs(users)
            self.create_events(users, clubs)
            self.create_connections(users)
            self.create_listings(users)

        self.stdout.write(self.style.SUCCESS("Sample data is ready."))
        self.stdout.write(f"Log in as any of: {', '.join(USERS)}")
        self.stdout.write(f"Password for all of them: {DEMO_PASSWORD}")
        self.stdout.write("'admin' is a superuser, so it can also open /admin/.")

    def remove(self):
        # Deleting the users also deletes their events, RSVPs, memberships,
        # connections and messages. Clubs are removed by name.
        Club.objects.filter(name__in=CLUBS).delete()
        User.objects.filter(username__in=USERS).delete()

    def create_users(self):
        users = {}
        for username, (first, last, year, major, major2, bio, interests, music, convo, luggage) in USERS.items():
            user = User.objects.create_user(
                username=username,
                email=f"{username}@bc.edu",
                password=DEMO_PASSWORD,
                first_name=first,
                last_name=last,
            )
            if username == "admin":
                user.is_staff = True
                user.is_superuser = True
                user.save()

            profile = Profile.objects.create(
                user=user,
                class_year=year,
                major=major,
                second_major=major2,
                bio=bio,
                conversation_level=convo,
                luggage_space_required=luggage,
                venmo_username=f"{username}-demo" if len(username) > 2 else "",
                cashapp_tag=f"{username}demo",
            )
            tags = list(Interest.objects.filter(category=Interest.INTEREST, name__in=interests))
            if music:
                tags += list(Interest.objects.filter(category=Interest.MUSIC, name=music))
            profile.interests.set(tags)
            users[username] = user
        return users

    def create_clubs(self, u):
        outing = Club.objects.create(name="BC Outing Club", status=Club.ACTIVE, join_policy=Club.OPEN)
        outing.managers.add(u["priya"])

        chess = Club.objects.create(name="Chess Club", status=Club.ACTIVE, join_policy=Club.REQUEST)
        chess.managers.add(u["sam"])

        # Waiting for an admin to approve it, so log in as admin to try that flow
        film = Club.objects.create(name="Film Society", status=Club.PENDING, join_policy=Club.REQUEST)
        film.managers.add(u["taylor"])
        ClubRequest.objects.create(
            requester=u["taylor"],
            club_name=film.name,
            club=film,
            explanation="Weekly screenings and discussions. We have 15 interested students.",
        )

        for name in ["alex", "jordan", "morgan"]:
            ClubMembership.objects.create(club=outing, user=u[name], status=ClubMembership.MEMBER)
        ClubMembership.objects.create(club=chess, user=u["alex"], status=ClubMembership.MEMBER)
        ClubMembership.objects.create(club=chess, user=u["jordan"], status=ClubMembership.REQUESTED)

        return {"outing": outing, "chess": chess, "film": film}

    def create_events(self, u, clubs):
        today = timezone.localdate()

        def day(offset):
            return today + timedelta(days=offset)

        def event(creator, tags=(), rsvps=(), **fields):
            e = Event.objects.create(creator=u[creator], **fields)
            e.tags.set([Tag.objects.get_or_create(name=t)[0] for t in tags])
            for name, status, seats in rsvps:
                Rsvp.objects.create(event=e, user=u[name], status=status, seats_offered=seats)
            return e

        G, W = Rsvp.GOING, Rsvp.WAITLIST

        # Social events
        event("alex", title="Friday study break",
              description="Snacks and quiet study in the lounge. Bring your problem sets.",
              event_type=Event.SOCIAL, date=day(0), time=time(20, 0),
              location="O'Neill Library, 3rd floor", ride_setting=Event.NO_RIDES,
              tags=["study", "food", "free"], rsvps=[("jordan", G, 0), ("sam", G, 0)])

        event("priya", club=clubs["outing"], title="Blue Hills day hike",
              description="Moderate 6-mile loop with great views. Carpool from campus.",
              event_type=Event.SOCIAL, date=day(3), time=time(9, 0),
              location="Blue Hills Reservation", ride_setting=Event.DRIVERS_WELCOME,
              capacity=10, tags=["outdoors", "club"],
              rsvps=[("morgan", G, 3), ("alex", G, 0), ("jordan", G, 0)])

        # Full, with a waitlist, so you can see what happens when someone leaves
        chess_event = event("sam", club=clubs["chess"], title="Blitz chess tournament",
              description="Five-minute games, Swiss format. Only a few boards available.",
              event_type=Event.SOCIAL, date=day(5), time=time(18, 30),
              location="Stokes Hall S195", ride_setting=Event.NO_RIDES, capacity=3,
              tags=["club", "free"],
              rsvps=[("alex", G, 0), ("priya", G, 0), ("morgan", G, 0), ("jordan", W, 0)])

        for username, body in [
            ("sam", "See you in Stokes S195! Boards and clocks are ready."),
            ("alex", "Do we need to bring anything for the first round?"),
            ("priya", "I have a spare board. I'll bring it along."),
        ]:
            EventMessage.objects.create(event=chess_event, author=u[username], body=body)

        event("morgan", title="Trader Joe's grocery run",
              description="Heading to the Coolidge Corner Trader Joe's. I'm driving, gas money appreciated.",
              event_type=Event.SOCIAL, date=day(2), time=time(14, 0),
              location="Trader Joe's, Coolidge Corner", ride_setting=Event.RIDE_PROVIDED,
              origin="Lower Campus garage", capacity=4, price_per_person=Decimal("3.00"),
              tags=["food"], rsvps=[("taylor", G, 0)])

        event("taylor", title="Movie night: classic noir",
              description="Watching The Third Man. Popcorn provided.",
              event_type=Event.SOCIAL, date=day(9), time=time(19, 30),
              location="Gasson 100", ride_setting=Event.NO_RIDES,
              tags=["late night", "free", "movies"])

        # A past event, for the "Past" filter
        event("alex", title="Pickup basketball",
              description="Casual 5s at the Plex. All skill levels.",
              event_type=Event.SOCIAL, date=day(-4), time=time(16, 0),
              location="Margot Connell Recreation Center", ride_setting=Event.NO_RIDES,
              tags=["sports"], rsvps=[("jordan", G, 0), ("morgan", G, 0)])

        # Ride requests: one already claimed by a driver, one still open
        event("jordan", title="Need a ride to Logan for Thanksgiving",
              description="Flight at 2 PM, one checked bag.",
              event_type=Event.REQUEST, date=day(10), time=time(10, 30),
              origin="Main Campus, Commonwealth Ave", destination="Logan Airport, Terminal B",
              price_per_person=Decimal("15.00"), rsvps=[("morgan", G, 3)])

        event("taylor", title="Ride to South Station",
              description="Catching the Amtrak home. Can leave any time after 4.",
              event_type=Event.REQUEST, date=day(4), time=time(16, 0),
              origin="Newton Campus", destination="South Station")

        # Rideshare: split an Uber or Lyft
        event("alex", title="Split an Uber to the Celtics game",
              description="Leaving after dinner. Splitting the fare four ways.",
              event_type=Event.RIDESHARE, date=day(6), time=time(18, 0),
              origin="Cleveland Circle", destination="TD Garden", capacity=4,
              price_per_person=Decimal("8.50"), tags=["sports", "late night"],
              rsvps=[("sam", G, 0)])

    def create_listings(self, u):
        def listing(seller, **fields):
            return Listing.objects.create(seller=u[seller], **fields)

        listing("alex", title="Intro to Microeconomics textbook",
                description="Mankiw, 9th edition. Some highlighting in the first few chapters.",
                category=Listing.TEXTBOOKS, condition=Listing.GOOD, price=Decimal("40.00"))
        listing("jordan", title="Mini fridge",
                description="3.1 cu ft, fits under a dorm desk. Pickup in Newton.",
                category=Listing.ELECTRONICS, condition=Listing.LIKE_NEW, price=Decimal("60.00"))
        listing("priya", title="Hiking backpack, 40L",
                description="Used on two trips. Rain cover included.",
                category=Listing.OTHER, condition=Listing.GOOD, price=Decimal("35.00"))
        listing("taylor", title="Desk lamp",
                description="Moving out and don't need it. Come grab it.",
                category=Listing.FURNITURE, condition=Listing.FAIR, price=Decimal("0.00"))

        # Alex is buying this, so log in as morgan to mark it sold or release it.
        # Claimed after it's created so Morgan gets the "wants to buy" notification.
        tickets = listing("morgan", title="Two tickets to the BC vs. Syracuse game",
                          description="Student section. Can't make it anymore.",
                          category=Listing.TICKETS, condition=Listing.NEW, price=Decimal("25.00"))
        tickets.status = Listing.RESERVED
        tickets.buyer = u["alex"]
        tickets.reserved_at = timezone.now()
        tickets.save()

    def create_connections(self, u):
        A, P = ConnectionRequest.Status.ACCEPTED, ConnectionRequest.Status.PENDING
        now = timezone.now()

        ConnectionRequest.objects.create(from_user=u["alex"], to_user=u["jordan"], status=A, responded_at=now)
        ConnectionRequest.objects.create(from_user=u["priya"], to_user=u["alex"], status=A, responded_at=now)
        # Waiting for alex to accept, so log in as alex to try it
        ConnectionRequest.objects.create(from_user=u["morgan"], to_user=u["alex"], status=P)
        ConnectionRequest.objects.create(from_user=u["alex"], to_user=u["taylor"], status=P)

        thread = [
            ("jordan", "alex", "Hey, are you still going to the Blue Hills hike?"),
            ("alex", "jordan", "Yeah! Morgan's driving. Want me to save you a seat?"),
            ("jordan", "alex", "Please, thanks!"),
        ]
        for i, (sender, recipient, body) in enumerate(thread):
            Message.objects.create(
                sender=u[sender], recipient=u[recipient], body=body,
                created_at=now - timedelta(minutes=30 - i * 5),
                read_at=now if i < 2 else None,
            )
