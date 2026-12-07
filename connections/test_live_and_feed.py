"""Live updates (navbar counts, new messages) and the activity feed."""
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from events.models import Event, Rsvp
from marketplace.models import Listing
from profiles.models import Profile

from .feed import build_feed
from .models import ConnectionRequest, Message

User = get_user_model()
ACCEPTED = ConnectionRequest.Status.ACCEPTED


def make_user(username):
    user = User.objects.create_user(username, password="pw")
    Profile.objects.create(user=user, class_year=2027, major="Economics")
    return user


def connect(a, b):
    return ConnectionRequest.objects.create(from_user=a, to_user=b, status=ACCEPTED, responded_at=timezone.now())


class LiveStatusTests(TestCase):
    def setUp(self):
        self.me = make_user("me")
        self.other = make_user("other")

    def test_requires_login(self):
        self.assertEqual(self.client.get(reverse("live_status")).status_code, 302)

    def test_counts_pending_requests_and_unread_messages(self):
        ConnectionRequest.objects.create(from_user=self.other, to_user=self.me)
        self.client.force_login(self.me)
        self.assertEqual(self.client.get(reverse("live_status")).json(),
                         {"pending_requests": 1, "unread_messages": 0})

        ConnectionRequest.objects.all().update(status=ACCEPTED)
        Message.objects.create(sender=self.other, recipient=self.me, body="hi")
        self.assertEqual(self.client.get(reverse("live_status")).json()["unread_messages"], 1)

    def test_navbar_badge_shows_total(self):
        ConnectionRequest.objects.create(from_user=self.other, to_user=self.me)
        self.client.force_login(self.me)
        self.assertContains(self.client.get(reverse("connections")), 'id="nav-alerts"')


class ThreadPollTests(TestCase):
    def setUp(self):
        self.me = make_user("me")
        self.friend = make_user("friend")
        self.stranger = make_user("stranger")
        connect(self.me, self.friend)
        self.client.force_login(self.me)

    def test_returns_only_newer_messages_and_marks_them_read(self):
        first = Message.objects.create(sender=self.friend, recipient=self.me, body="one")
        Message.objects.create(sender=self.friend, recipient=self.me, body="two\nlines")
        url = reverse("thread_poll", args=[self.friend.id])

        data = self.client.get(url, {"after": first.id}).json()
        self.assertEqual([m["body"] for m in data["messages"]], ["two\nlines"])
        self.assertFalse(data["messages"][0]["mine"])
        self.assertEqual(Message.objects.filter(read_at__isnull=True).count(), 1)  # "one" not returned yet

        data = self.client.get(url, {"after": 0}).json()
        self.assertEqual(len(data["messages"]), 2)
        self.assertFalse(Message.objects.filter(read_at__isnull=True).exists())

    def test_bad_after_value_returns_everything(self):
        Message.objects.create(sender=self.me, recipient=self.friend, body="hey")
        data = self.client.get(reverse("thread_poll", args=[self.friend.id]), {"after": "abc"}).json()
        self.assertEqual(len(data["messages"]), 1)
        self.assertTrue(data["messages"][0]["mine"])

    def test_cannot_poll_someone_you_are_not_connected_to(self):
        response = self.client.get(reverse("thread_poll", args=[self.stranger.id]))
        self.assertEqual(response.status_code, 404)


class ActivityFeedTests(TestCase):
    def setUp(self):
        self.me = make_user("me")
        self.friend = make_user("friend")
        self.friend2 = make_user("friend2")
        self.stranger = make_user("stranger")
        connect(self.me, self.friend)
        connect(self.friend, self.friend2)  # a connection of my friend, not mine
        self.day = timezone.localdate() + timedelta(days=3)

    def event(self, creator, title, days=3):
        return Event.objects.create(
            title=title, description="d", event_type=Event.SOCIAL, creator=creator,
            date=timezone.localdate() + timedelta(days=days), time="18:00", location="Gasson",
        )

    def feed(self):
        return [(i["who"].username, i["verb"], i["target"]) for i in build_feed(self.me)]

    def test_shows_what_connections_did(self):
        self.event(self.friend, "Friend party")
        other = self.event(self.friend2, "Trivia night")
        Rsvp.objects.create(event=other, user=self.friend, status=Rsvp.GOING)
        Listing.objects.create(seller=self.friend, title="Calc book", description="d", price=Decimal("20"))

        feed = self.feed()
        self.assertIn(("friend", "posted", "Friend party"), feed)
        self.assertIn(("friend", "is going to", "Trivia night"), feed)
        self.assertIn(("friend", "is selling", "Calc book"), feed)
        self.assertIn(("friend", "connected with", "friend2"), feed)

    def test_hides_strangers_and_my_own_connections(self):
        self.event(self.stranger, "Stranger party")
        Listing.objects.create(seller=self.stranger, title="Stranger lamp", description="d", price=Decimal("5"))
        feed = self.feed()
        self.assertFalse([f for f in feed if f[0] == "stranger" or "Stranger" in f[2]])
        self.assertNotIn(("friend", "connected with", "me"), feed)

    def test_skips_past_events_waitlists_sold_items_and_duplicates(self):
        own = self.event(self.friend, "Own event")
        Rsvp.objects.create(event=own, user=self.friend, status=Rsvp.GOING)
        self.event(self.friend, "Old event", days=-2)
        full = self.event(self.friend2, "Full event")
        Rsvp.objects.create(event=full, user=self.friend, status=Rsvp.WAITLIST)
        Listing.objects.create(seller=self.friend, title="Sold lamp", description="d",
                               price=Decimal("5"), status=Listing.SOLD)

        feed = self.feed()
        self.assertEqual([f for f in feed if f[2] == "Own event"], [("friend", "posted", "Own event")])
        self.assertFalse([f for f in feed if f[2] in ("Old event", "Full event", "Sold lamp")])

    def test_newest_first(self):
        older = self.event(self.friend, "Older")
        Event.objects.filter(pk=older.pk).update(created_at=timezone.now() - timedelta(days=2))
        self.event(self.friend, "Newer")
        targets = [f[2] for f in self.feed() if f[1] == "posted"]
        self.assertEqual(targets, ["Newer", "Older"])

    def test_empty_without_connections(self):
        self.assertEqual(build_feed(self.stranger), [])

    def test_activity_page_and_home_preview(self):
        self.event(self.friend, "Friend party")
        self.client.force_login(self.me)
        self.assertContains(self.client.get(reverse("activity")), "Friend party")
        self.assertContains(self.client.get(reverse("home")), "Friend party")

        self.client.force_login(self.stranger)
        self.assertContains(self.client.get(reverse("activity")), "Nothing here yet")

    def test_activity_page_requires_login(self):
        self.assertEqual(self.client.get(reverse("activity")).status_code, 302)
