from datetime import time, timedelta

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from connections.models import ConnectionRequest, Message
from events.models import Event, Rsvp
from marketplace.models import Listing
from profiles.models import Profile

from .models import Block, Report


def make_user(username):
    user = User.objects.create_user(username=username, first_name=username.title(), last_name="Test")
    Profile.objects.create(user=user, class_year=2027, major="Economics")
    return user


def make_event(creator, capacity=None):
    return Event.objects.create(
        title=f"{creator.username}'s event", description="Desc", event_type=Event.SOCIAL,
        creator=creator, date=timezone.localdate() + timedelta(days=7), time=time(18, 0),
        location="Corcoran", ride_setting=Event.NO_RIDES, capacity=capacity,
    )


def make_listing(seller, **extra):
    return Listing.objects.create(seller=seller, title="Desk lamp", description="Works",
                                  price=15, **extra)


class BlockTests(TestCase):
    def setUp(self):
        self.me = make_user("me")
        self.them = make_user("them")
        self.client.force_login(self.me)

    def block(self):
        return self.client.post(reverse("block_user", args=[self.them.id]))

    def test_block_removes_connection_and_messaging(self):
        ConnectionRequest.objects.create(from_user=self.me, to_user=self.them, status="accepted")
        self.block()
        self.assertTrue(Block.objects.filter(blocker=self.me, blocked=self.them).exists())
        self.assertFalse(ConnectionRequest.between(self.me, self.them).exists())
        self.assertEqual(self.client.get(reverse("thread", args=[self.them.id])).status_code, 404)

    def test_cannot_block_yourself(self):
        response = self.client.post(reverse("block_user", args=[self.me.id]))
        self.assertEqual(response.status_code, 404)

    def test_neither_side_can_send_a_connection_request(self):
        self.block()
        self.assertEqual(self.client.post(reverse("connection_send", args=[self.them.id])).status_code, 404)
        self.client.force_login(self.them)
        self.assertEqual(self.client.post(reverse("connection_send", args=[self.me.id])).status_code, 404)
        self.assertFalse(ConnectionRequest.between(self.me, self.them).exists())

    def test_blocked_person_cannot_see_blockers_profile(self):
        self.block()
        self.client.force_login(self.them)
        self.assertEqual(self.client.get(reverse("student_profile", args=[self.me.id])).status_code, 404)

    def test_blocker_sees_unblock_on_their_profile(self):
        self.block()
        response = self.client.get(reverse("student_profile", args=[self.them.id]))
        self.assertContains(response, "Unblock")

    def test_hidden_from_people_you_may_know(self):
        self.block()
        response = self.client.get(reverse("connections"))
        self.assertNotIn(self.them.id, [p["id"] for p in response.context["suggestions"]])

    def test_events_hidden_both_ways(self):
        their_event = make_event(self.them)
        self.block()
        self.assertNotIn(their_event, self.client.get(reverse("events")).context["events"])
        self.assertEqual(self.client.get(reverse("event_detail", args=[their_event.id])).status_code, 404)
        self.client.force_login(self.them)
        my_event = make_event(self.me)
        self.assertNotIn(my_event, self.client.get(reverse("events")).context["events"])

    def test_cannot_rsvp_to_blocked_persons_event(self):
        event = make_event(self.them)
        self.block()
        self.client.post(reverse("event_rsvp", args=[event.id]), {"action": "join", "seats_offered": 0})
        self.assertFalse(Rsvp.objects.filter(event=event, user=self.me).exists())

    def test_block_removes_rsvp_and_moves_waitlist_up(self):
        event = make_event(self.me, capacity=1)
        Rsvp.objects.create(event=event, user=self.them, status=Rsvp.GOING)
        other = make_user("other")
        waiting = Rsvp.objects.create(event=event, user=other, status=Rsvp.WAITLIST)
        self.block()
        self.assertFalse(Rsvp.objects.filter(event=event, user=self.them).exists())
        waiting.refresh_from_db()
        self.assertEqual(waiting.status, Rsvp.GOING)

    def test_listings_hidden_and_cannot_buy(self):
        listing = make_listing(self.them)
        self.block()
        self.assertNotIn(listing, self.client.get(reverse("marketplace")).context["listings"])
        self.assertEqual(self.client.get(reverse("listing_detail", args=[listing.id])).status_code, 404)
        self.client.post(reverse("listing_buy", args=[listing.id]))
        listing.refresh_from_db()
        self.assertEqual(listing.status, Listing.AVAILABLE)

    def test_block_calls_off_pending_sale(self):
        listing = make_listing(self.me, status=Listing.RESERVED, buyer=self.them,
                               reserved_at=timezone.now())
        self.block()
        listing.refresh_from_db()
        self.assertEqual(listing.status, Listing.AVAILABLE)
        self.assertIsNone(listing.buyer)

    def test_old_messages_are_kept(self):
        Message.objects.create(sender=self.them, recipient=self.me, body="hi")
        self.block()
        self.assertEqual(Message.between(self.me, self.them).count(), 1)

    def test_unblock(self):
        self.block()
        self.client.post(reverse("unblock_user", args=[self.them.id]))
        self.assertFalse(Block.objects.exists())
        self.client.force_login(self.them)
        self.assertEqual(self.client.get(reverse("student_profile", args=[self.me.id])).status_code, 200)

    def test_only_the_blocker_can_unblock(self):
        self.block()
        self.client.force_login(self.them)
        self.client.post(reverse("unblock_user", args=[self.me.id]))
        self.assertTrue(Block.objects.exists())

    def test_blocked_list_page(self):
        self.block()
        self.assertContains(self.client.get(reverse("blocked_list")), "Them Test")


class ReportTests(TestCase):
    def setUp(self):
        self.me = make_user("me")
        self.them = make_user("them")
        self.client.force_login(self.me)
        self.url = reverse("report_user", args=[self.them.id])

    def test_form_loads(self):
        self.assertEqual(self.client.get(self.url).status_code, 200)

    def test_report_and_block(self):
        self.client.post(self.url, {"reason": Report.UNSAFE, "details": "Ran a red light", "also_block": "on"})
        report = Report.objects.get()
        self.assertEqual((report.reporter, report.reported, report.status), (self.me, self.them, Report.OPEN))
        self.assertTrue(Block.objects.filter(blocker=self.me, blocked=self.them).exists())

    def test_report_without_blocking(self):
        self.client.post(self.url, {"reason": Report.SCAM})
        self.assertEqual(Report.objects.count(), 1)
        self.assertFalse(Block.objects.exists())

    def test_reason_is_required(self):
        self.client.post(self.url, {"details": "no reason given"})
        self.assertFalse(Report.objects.exists())

    def test_cannot_report_yourself(self):
        self.assertEqual(self.client.get(reverse("report_user", args=[self.me.id])).status_code, 404)

    def test_can_still_report_someone_you_blocked(self):
        Block.objects.create(blocker=self.me, blocked=self.them)
        self.client.post(self.url, {"reason": Report.HARASSMENT})
        self.assertEqual(Report.objects.count(), 1)