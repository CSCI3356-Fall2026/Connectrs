"""Fake students to demo the Connections and Messages pages for now.

    python manage.py seed_demo                 # seed for every real account in the database
    python manage.py seed_demo --user chloe    # seed for one account (username or email)
    python manage.py seed_demo --clear         # remove every demo student and their data

Demo students have usernames starting with "demo_" and can't log in.
Running the command again resets the demo requests, so you can re-test Accept / Decline.
"""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from connections.models import ConnectionRequest, Message
from profiles.models import Profile

User = get_user_model()
PREFIX = "demo_"

# (first, last, class year, major)
STUDENTS = {
    "casey": ("Casey", "Nguyen", 2027, "Economics"),
    "liam": ("Liam", "O'Brien", 2028, "Finance"),
    "ravi": ("Ravi", "Patel", 2027, "Computer Science"),
    "emma": ("Emma", "Sullivan", 2028, "Nursing"),
    "noah": ("Noah", "Williams", 2026, "Biology"),
    "sofia": ("Sofia", "Martinez", 2027, "Psychology"),
    "oliver": ("Oliver", "Chen", 2028, "Accounting"),
    "grace": ("Grace", "Kim", 2026, "English"),
    "maya": ("Maya", "Rodriguez", 2029, "Political Science"),
    "jack": ("Jack", "Murphy", 2027, "History"),
}

RECEIVED = [("casey", 0), ("liam", 1), ("ravi", 2)]   # (student, days ago)
SENT = [("emma", 1), ("noah", 16)]
ACCEPTED = [("sofia", 17), ("oliver", 19), ("grace", 22)]
# maya and jack get no request, so they show up under "People you may know"

# (student, [(minutes ago, who is talking, text)])
CHATS = {
    "sofia": [
        (60 * 26, "them", "Hey! Are you still heading to Logan on Friday?"),
        (60 * 25, "me", "Yes, my flight is at 6:40. Want to split a ride?"),
        (60 * 25 - 5, "them", "Definitely. I can be at Gasson by 3:30."),
        (40, "them", "Just booked it. See you at 3:30!"),
    ],
    "oliver": [
        (60 * 50, "me", "Thanks for the ride to Trader Joe's earlier"),
        (60 * 49, "them", "Anytime. I go most Sundays if you want to come again"),
    ],
    "grace": [],
}


class Command(BaseCommand):
    help = "Create demo students, connection requests, and messages for testing."

    def add_arguments(self, parser):
        parser.add_argument("--user", help="Username or email to seed for (default: every real account)")
        parser.add_argument("--clear", action="store_true", help="Delete all demo students and their data")

    @transaction.atomic
    def handle(self, *args, **options):
        if options["clear"]:
            count, _ = User.objects.filter(username__startswith=PREFIX).delete()
            self.stdout.write(self.style.SUCCESS(f"Removed demo data ({count} rows)."))
            return

        targets = self.find_targets(options.get("user"))
        demo = {key: self.make_student(key, *info) for key, info in STUDENTS.items()}

        for me in targets:
            self.seed_for(me, demo)
            self.stdout.write(self.style.SUCCESS(
                f"Seeded connections and messages for {me.get_full_name() or me.username}."
            ))

    def find_targets(self, who):
        real = User.objects.exclude(username__startswith=PREFIX)
        if who:
            user = real.filter(username=who).first() or real.filter(email__iexact=who).first()
            if not user:
                raise CommandError(f"No account found for '{who}'.")
            return [user]
        users = list(real)
        if not users:
            raise CommandError("No accounts yet. Log in with Google once, then run this again.")
        return users

    def make_student(self, key, first, last, year, major):
        user, created = User.objects.get_or_create(
            username=f"{PREFIX}{key}",
            defaults={"first_name": first, "last_name": last, "email": f"{key}@demo.connectrs.local"},
        )
        if created:
            user.set_unusable_password()
            user.save()
        Profile.objects.update_or_create(user=user, defaults={"class_year": year, "major": major})
        return user

    def seed_for(self, me, demo):
        now = timezone.now()

        # Start fresh between this account and the demo students
        demo_users = list(demo.values())
        ConnectionRequest.objects.filter(from_user=me, to_user__in=demo_users).delete()
        ConnectionRequest.objects.filter(to_user=me, from_user__in=demo_users).delete()
        Message.objects.filter(sender=me, recipient__in=demo_users).delete()
        Message.objects.filter(recipient=me, sender__in=demo_users).delete()

        for key, days in RECEIVED:
            ConnectionRequest.objects.create(
                from_user=demo[key], to_user=me,
                created_at=now - timedelta(days=days, minutes=20),
            )
        for key, days in SENT:
            ConnectionRequest.objects.create(
                from_user=me, to_user=demo[key],
                created_at=now - timedelta(days=days, minutes=20),
            )
        for key, days in ACCEPTED:
            ConnectionRequest.objects.create(
                from_user=demo[key], to_user=me, status=ConnectionRequest.Status.ACCEPTED,
                created_at=now - timedelta(days=days + 1),
                responded_at=now - timedelta(days=days),
            )

        for key, lines in CHATS.items():
            them = demo[key]
            for minutes_ago, speaker, text in lines:
                sent_at = now - timedelta(minutes=minutes_ago)
                mine = speaker == "me"
                Message.objects.create(
                    sender=me if mine else them,
                    recipient=them if mine else me,
                    body=text,
                    created_at=sent_at,
                    # Leave only Sofia's newest message unread so the badge shows up
                    read_at=None if (key == "sofia" and minutes_ago < 60) else sent_at,
                )
