from datetime import date, time

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from connections.models import ConnectionRequest, Message
from events.models import Event, Rsvp

from .models import Notification

User = get_user_model()
Kind = Notification.Kind


def make_event(creator, event_type=Event.SOCIAL, capacity=None):
    return Event.objects.create(
        title="Movie night", description="Popcorn provided", event_type=event_type,
        creator=creator, date=date(2030, 1, 1), time=time(19, 0),
        origin="Gasson", destination="Logan", location="Gasson 100", capacity=capacity,
    )


class NotificationTests(TestCase):
    def setUp(self):
        self.me = User.objects.create_user("me", first_name="Chloe", last_name="Ong")
        self.casey = User.objects.create_user("casey", first_name="Casey", last_name="Nguyen")
        self.sam = User.objects.create_user("sam", first_name="Sam", last_name="Lee")

    def kinds_for(self, user):
        return list(Notification.objects.filter(recipient=user).values_list("kind", flat=True))

    # ----- Connections -----

    def test_request_received_and_accepted(self):
        req = ConnectionRequest.objects.create(from_user=self.casey, to_user=self.me)
        self.assertEqual(self.kinds_for(self.me), [Kind.CONNECTION_REQUEST])

        req.status = ConnectionRequest.Status.ACCEPTED
        req.save()
        self.assertEqual(self.kinds_for(self.casey), [Kind.CONNECTION_ACCEPTED])

    def test_declining_sends_nothing(self):
        req = ConnectionRequest.objects.create(from_user=self.casey, to_user=self.me)
        req.status = ConnectionRequest.Status.DECLINED
        req.save()
        self.assertEqual(self.kinds_for(self.casey), [])

    # ----- Messages -----

    def test_one_alert_per_sender_until_read(self):
        for text in ["hi", "are you there?", "hello??"]:
            Message.objects.create(sender=self.casey, recipient=self.me, body=text)
        self.assertEqual(self.kinds_for(self.me), [Kind.MESSAGE])

        Notification.objects.update(read_at="2030-01-01T00:00Z")
        Message.objects.create(sender=self.casey, recipient=self.me, body="one more")
        self.assertEqual(Notification.objects.filter(recipient=self.me, read_at__isnull=True).count(), 1)

    # ----- RSVPs -----

    def test_rsvp_to_my_event_notifies_me(self):
        event = make_event(self.me)
        Rsvp.objects.create(event=event, user=self.casey)
        n = Notification.objects.get(recipient=self.me)
        self.assertEqual(n.kind, Kind.RSVP)
        self.assertIn("Casey Nguyen is going to Movie night", n.text)

    def test_driver_offering_on_ride_request(self):
        event = make_event(self.me, event_type=Event.REQUEST)
        Rsvp.objects.create(event=event, user=self.casey, seats_offered=3)
        self.assertEqual(self.kinds_for(self.me), [Kind.RIDE_CLAIMED])

    def test_rsvp_to_own_event_sends_nothing(self):
        event = make_event(self.me)
        Rsvp.objects.create(event=event, user=self.me)
        self.assertEqual(self.kinds_for(self.me), [])

    def test_waitlist_promotion_through_the_real_page(self):
        """Uses the events app's own RSVP view, so this checks the whole flow."""
        event = make_event(self.me, capacity=1)
        Rsvp.objects.create(event=event, user=self.casey)
        Rsvp.objects.create(event=event, user=self.sam, status=Rsvp.WAITLIST)

        self.client.force_login(self.casey)
        self.client.post(reverse("event_rsvp", args=[event.id]), {"action": "leave"})

        self.assertEqual(Rsvp.objects.get(user=self.sam).status, Rsvp.GOING)
        self.assertEqual(self.kinds_for(self.sam), [Kind.WAITLIST_PROMOTED])

    # ----- Pages -----

    def test_page_loads_and_opening_marks_read(self):
        ConnectionRequest.objects.create(from_user=self.casey, to_user=self.me)
        n = Notification.objects.get(recipient=self.me)
        self.client.force_login(self.me)

        self.assertContains(self.client.get(reverse("notifications")), "Casey Nguyen wants to connect")
        response = self.client.get(reverse("notification_open", args=[n.pk]))
        self.assertRedirects(response, n.link, fetch_redirect_response=False)
        n.refresh_from_db()
        self.assertIsNotNone(n.read_at)

    def test_cannot_open_someone_elses_notification(self):
        ConnectionRequest.objects.create(from_user=self.casey, to_user=self.me)
        n = Notification.objects.get(recipient=self.me)
        self.client.force_login(self.sam)
        self.assertEqual(self.client.get(reverse("notification_open", args=[n.pk])).status_code, 404)
        n.refresh_from_db()
        self.assertIsNone(n.read_at)

    def test_unread_count_and_mark_all_read(self):
        ConnectionRequest.objects.create(from_user=self.casey, to_user=self.me)
        ConnectionRequest.objects.create(from_user=self.sam, to_user=self.me)
        self.client.force_login(self.me)
        self.assertEqual(self.client.get(reverse("notifications_unread")).json(), {"unread": 2})

        self.client.post(reverse("notifications_read_all"))
        self.assertEqual(self.client.get(reverse("notifications_unread")).json(), {"unread": 0})

    # ----- Cleanup -----

    def test_cancelled_request_removes_its_notification(self):
        req = ConnectionRequest.objects.create(from_user=self.casey, to_user=self.me)
        req.delete()
        self.assertEqual(self.kinds_for(self.me), [])

    def test_leaving_an_event_removes_the_rsvp_notification(self):
        event = make_event(self.me)
        rsvp = Rsvp.objects.create(event=event, user=self.casey)
        rsvp.delete()
        self.assertEqual(self.kinds_for(self.me), [])

    def test_rerunning_the_demo_command_does_not_duplicate(self):
        from django.core.management import call_command
        for _ in range(2):
            call_command("demo", user="me", stdout=open("/dev/null", "w"))
        texts = list(Notification.objects.filter(recipient=self.me).values_list("text", flat=True))
        self.assertEqual(len(texts), len(set(texts)))

    
    # ----- Reading a chat clears its notification -----

    def test_opening_the_chat_clears_the_message_notification(self):
        ConnectionRequest.objects.create(
            from_user=self.casey, to_user=self.me, status=ConnectionRequest.Status.ACCEPTED
        )
        Message.objects.create(sender=self.casey, recipient=self.me, body="hi")
        self.client.force_login(self.me)

        self.client.get(reverse("thread", args=[self.casey.id]))

        n = Notification.objects.get(recipient=self.me, kind=Kind.MESSAGE)
        self.assertIsNotNone(n.read_at)
