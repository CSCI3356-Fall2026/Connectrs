"""Venmo / Cash App payments, deleting events, and the live events version token."""
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from profiles.models import Profile

from .models import Event, Payment, Rsvp

User = get_user_model()


def make_user(username, venmo="", cashapp=""):
    user = User.objects.create_user(username, password="pw")
    Profile.objects.create(user=user, class_year=2027, major="Economics",
                           venmo_username=venmo, cashapp_tag=cashapp)
    return user


def make_ride(creator, **overrides):
    fields = dict(
        title="Airport run", description="d", event_type=Event.RIDESHARE, creator=creator,
        date=timezone.localdate() + timedelta(days=2), time="09:00",
        origin="BC", destination="Logan", price_per_person=Decimal("12.50"),
    )
    fields.update(overrides)
    return Event.objects.create(**fields)


class PayeeTests(TestCase):
    def setUp(self):
        self.creator = make_user("creator")
        self.driver = make_user("driver")
        self.rider = make_user("rider")

    def test_outside_ride_pays_the_creator(self):
        ride = make_ride(self.creator)
        Rsvp.objects.create(event=ride, user=self.rider, status=Rsvp.GOING)
        self.assertEqual(ride.payee, self.creator)

    def test_bc_driver_is_paid(self):
        ride = make_ride(self.creator, event_type=Event.REQUEST)
        Rsvp.objects.create(event=ride, user=self.driver, status=Rsvp.GOING, seats_offered=3)
        self.assertEqual(ride.payee, self.driver)

    def test_payments_only_for_priced_rides(self):
        self.assertTrue(make_ride(self.creator).has_payments)
        self.assertFalse(make_ride(self.creator, price_per_person=None).has_payments)
        self.assertFalse(make_ride(self.creator, price_per_person=Decimal("0")).has_payments)
        social = make_ride(self.creator, event_type=Event.SOCIAL, ride_setting=Event.NO_RIDES, location="x")
        self.assertFalse(social.has_payments)


class PaymentPageTests(TestCase):
    def setUp(self):
        self.creator = make_user("creator", venmo="creator-v", cashapp="creatorcash")
        self.rider = make_user("rider")
        self.outsider = make_user("outsider")
        self.ride = make_ride(self.creator)
        Rsvp.objects.create(event=self.ride, user=self.rider, status=Rsvp.GOING)
        self.url = reverse("event_detail", args=[self.ride.id])
        self.paid_url = reverse("event_paid", args=[self.ride.id])

    def test_rider_sees_prefilled_pay_links(self):
        self.client.force_login(self.rider)
        response = self.client.get(self.url)
        self.assertContains(response, "https://venmo.com/creator-v?txn=pay&amp;amount=12.50")
        self.assertContains(response, "https://cash.app/$creatorcash/12.50")

    def test_only_people_on_the_ride_see_payments(self):
        self.assertNotContains(self.client.get(self.url), "venmo.com")
        self.client.force_login(self.outsider)
        self.assertNotContains(self.client.get(self.url), "venmo.com")
        self.assertEqual(self.client.post(self.paid_url).status_code, 404)

    def test_rider_marks_own_share_paid_and_undoes_it(self):
        self.client.force_login(self.rider)
        self.client.post(self.paid_url, {"action": "paid"})
        self.assertTrue(Payment.objects.filter(event=self.ride, payer=self.rider).exists())
        self.client.post(self.paid_url, {"action": "unpaid"})
        self.assertFalse(Payment.objects.exists())

    def test_rider_cannot_mark_someone_else(self):
        self.client.force_login(self.rider)
        response = self.client.post(self.paid_url, {"payer": self.creator.id, "action": "paid"})
        self.assertEqual(response.status_code, 404)

    def test_payee_sees_who_paid_and_can_mark_riders(self):
        self.client.force_login(self.creator)
        self.assertContains(self.client.get(self.url), "0 of 1 paid")
        self.client.post(self.paid_url, {"payer": self.rider.id, "action": "paid"})
        self.assertEqual(Payment.objects.get().marked_by, self.creator)
        self.assertContains(self.client.get(self.url), "1 of 1 paid")


class DeleteEventTests(TestCase):
    def setUp(self):
        self.creator = make_user("creator")
        self.other = make_user("other")
        self.ride = make_ride(self.creator)

    def test_only_creator_can_delete(self):
        self.client.force_login(self.other)
        response = self.client.post(reverse("event_delete", args=[self.ride.id]))
        self.assertEqual(response.status_code, 404)
        self.client.force_login(self.creator)
        self.client.post(reverse("event_delete", args=[self.ride.id]))
        self.assertFalse(Event.objects.exists())


class EventsVersionTests(TestCase):
    def setUp(self):
        self.creator = make_user("creator")
        self.rider = make_user("rider")

    def version(self):
        return self.client.get(reverse("events_version")).json()["version"]

    def test_changes_when_events_rsvps_or_payments_change(self):
        v0 = self.version()
        ride = make_ride(self.creator)
        v1 = self.version()
        self.assertNotEqual(v0, v1)
        rsvp = Rsvp.objects.create(event=ride, user=self.rider, status=Rsvp.GOING)
        v2 = self.version()
        self.assertNotEqual(v1, v2)
        Payment.objects.create(event=ride, payer=self.rider, marked_by=self.rider)
        v3 = self.version()
        self.assertNotEqual(v2, v3)
        rsvp.delete()
        self.assertNotEqual(v3, self.version())

    def test_stays_the_same_when_nothing_changes(self):
        make_ride(self.creator)
        self.assertEqual(self.version(), self.version())
