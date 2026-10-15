from datetime import time, timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .forms import EventForm
from .models import Event, Rsvp


def future_date():
    return timezone.localdate() + timedelta(days=30)


def event_data(**overrides):
    data = {
        "title": "Test event",
        "event_type": Event.SOCIAL,
        "description": "Desc",
        "date": future_date().isoformat(),
        "time": "18:00",
        "location": "Corcoran Commons",
        "ride_setting": Event.NO_RIDES,
        "origin": "",
        "destination": "",
        "capacity": "",
        "price_per_person": "",
    }
    data.update(overrides)
    return data


def ride_data(**overrides):
    data = event_data(
        event_type=Event.REQUEST, location="", ride_setting="",
        origin="Chestnut Hill", destination="Logan Airport",
    )
    data.update(overrides)
    return data


class EventFormTypeTests(TestCase):

    def test_type_dropdown_has_three_types_only(self):
        values = [value for value, _ in EventForm()["event_type"].field.choices if value]
        self.assertEqual(values, ["REQUEST", "RIDESHARE", "SOCIAL"])

    def test_type_is_required(self):
        form = EventForm(data=event_data(event_type=""))
        self.assertFalse(form.is_valid())
        self.assertIn("event_type", form.errors)

    def test_social_needs_location(self):
        form = EventForm(data=event_data(location=""))
        self.assertFalse(form.is_valid())
        self.assertIn("location", form.errors)

    def test_request_needs_route(self):
        form = EventForm(data=ride_data(origin="", destination=""))
        self.assertFalse(form.is_valid())
        self.assertIn("origin", form.errors)
        self.assertIn("destination", form.errors)

    def test_rideshare_with_route_is_valid(self):
        form = EventForm(data=ride_data(event_type=Event.RIDESHARE, capacity="3", price_per_person="20"))
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["capacity"], 3)

    def test_request_drops_seats_and_location(self):
        form = EventForm(data=ride_data(capacity="3", location="Mods"))
        self.assertTrue(form.is_valid(), form.errors)
        self.assertIsNone(form.cleaned_data["capacity"])
        self.assertEqual(form.cleaned_data["location"], "")

    def test_rides_are_not_social(self):
        form = EventForm(data=ride_data())
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["ride_setting"], "")


class SocialRideSettingTests(TestCase):

    def test_no_rides_clears_ride_fields(self):
        form = EventForm(data=event_data(
            origin="Chestnut Hill", destination="Logan", capacity="3", price_per_person="5",
        ))
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["origin"], "")
        self.assertEqual(form.cleaned_data["destination"], "")
        self.assertIsNone(form.cleaned_data["capacity"])
        self.assertIsNone(form.cleaned_data["price_per_person"])

    def test_drivers_welcome_keeps_pickup_optional(self):
        form = EventForm(data=event_data(ride_setting=Event.DRIVERS_WELCOME))
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["origin"], "")

    def test_drivers_welcome_clears_pickup(self):
        # The creator isn't providing the ride, so no pickup point
        form = EventForm(data=event_data(
            ride_setting=Event.DRIVERS_WELCOME, origin="Mods",
        ))
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["origin"], "")

    def test_ride_provided_needs_pickup(self):
        form = EventForm(data=event_data(ride_setting=Event.RIDE_PROVIDED))
        self.assertFalse(form.is_valid())
        self.assertIn("origin", form.errors)

    def test_ride_provided_with_seats_and_price(self):
        form = EventForm(data=event_data(
            ride_setting=Event.RIDE_PROVIDED, origin="Lyons Hall",
            capacity="4", price_per_person="$5",
        ))
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["capacity"], 4)
        self.assertEqual(form.cleaned_data["price_per_person"], Decimal("5.00"))

    def test_blank_setting_defaults_to_no_rides(self):
        form = EventForm(data=event_data(ride_setting=""))
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["ride_setting"], Event.NO_RIDES)


class EventFormDateTimeTests(TestCase):

    def test_past_date_rejected(self):
        yesterday = (timezone.localdate() - timedelta(days=1)).isoformat()
        form = EventForm(data=event_data(date=yesterday))
        self.assertFalse(form.is_valid())
        self.assertIn("date", form.errors)

    def test_date_accepts_typed_formats(self):
        future = future_date()
        form = EventForm(data=event_data(date=future.strftime("%m/%d/%Y")))
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["date"], future)

    def test_time_accepts_am_pm(self):
        form = EventForm(data=event_data(time="6:30 pm"))
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["time"], time(18, 30))

    def test_time_accepts_bare_hour_pm(self):
        form = EventForm(data=event_data(time="6pm"))
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["time"], time(18, 0))


class EventFormPriceTests(TestCase):

    def price_for(self, raw):
        form = EventForm(data=ride_data(price_per_person=raw))
        return form.is_valid(), form

    def test_accepts_dollar_sign_and_commas(self):
        ok, form = self.price_for("$1,200.5")
        self.assertTrue(ok, form.errors)
        self.assertEqual(form.cleaned_data["price_per_person"], Decimal("1200.50"))

    def test_whole_number(self):
        ok, form = self.price_for("5")
        self.assertTrue(ok, form.errors)
        self.assertEqual(form.cleaned_data["price_per_person"], Decimal("5.00"))

    def test_zero_is_free(self):
        ok, form = self.price_for("0")
        self.assertTrue(ok, form.errors)
        self.assertEqual(form.cleaned_data["price_per_person"], Decimal("0.00"))

    def test_blank_is_none(self):
        ok, form = self.price_for("")
        self.assertTrue(ok, form.errors)
        self.assertIsNone(form.cleaned_data["price_per_person"])

    def test_negative_rejected(self):
        ok, form = self.price_for("-3")
        self.assertFalse(ok)
        self.assertIn("price_per_person", form.errors)

    def test_three_decimals_rejected(self):
        ok, form = self.price_for("12.345")
        self.assertFalse(ok)
        self.assertIn("price_per_person", form.errors)

    def test_text_rejected(self):
        ok, form = self.price_for("ten bucks")
        self.assertFalse(ok)
        self.assertIn("price_per_person", form.errors)

    def test_too_large_rejected(self):
        ok, form = self.price_for("10000")
        self.assertFalse(ok)
        self.assertIn("price_per_person", form.errors)

    def test_seats_must_be_positive(self):
        form = EventForm(data=ride_data(event_type=Event.RIDESHARE, capacity="0"))
        self.assertFalse(form.is_valid())
        self.assertIn("capacity", form.errors)


class EventViewTests(TestCase):

    def setUp(self):
        self.user = User.objects.create_user("student", password="pw-123456")
        self.social = Event.objects.create(
            title="Study break", description="d", event_type=Event.SOCIAL,
            date=future_date(), time=time(18, 0), location="Mods",
            ride_setting=Event.DRIVERS_WELCOME, creator=self.user,
        )
        self.ride = Event.objects.create(
            title="Airport run", description="d", event_type=Event.REQUEST,
            date=future_date(), time=time(9, 0),
            origin="Chestnut Hill", destination="Logan", creator=self.user,
        )
        self.rideshare = Event.objects.create(
            title="Uber to Logan", description="d", event_type=Event.RIDESHARE,
            date=future_date(), time=time(5, 0), origin="Chestnut Hill",
            destination="Logan", capacity=3, creator=self.user,
        )

    def login(self):
        self.client.login(username="student", password="pw-123456")

    def test_filter_social_only(self):
        response = self.client.get(reverse("events"), {"type": "social"})
        self.assertEqual(list(response.context["events"]), [self.social])

    def test_filter_rideshare_only(self):
        response = self.client.get(reverse("events"), {"type": "rideshare"})
        self.assertEqual(list(response.context["events"]), [self.rideshare])

    def test_unknown_filter_shows_all(self):
        response = self.client.get(reverse("events"), {"type": "bogus"})
        self.assertEqual(len(response.context["events"]), 3)

    def test_create_requires_login(self):
        response = self.client.post(reverse("create_event"), event_data())
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Event.objects.count(), 3)

    def test_create_page_renders_for_logged_in_user(self):
        self.login()
        response = self.client.get(reverse("create_event"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'data-field="location"')
        self.assertContains(response, 'data-types="SOCIAL"')
        self.assertContains(response, "<script>")

    def test_create_page_starts_with_only_basic_fields_shown(self):
        self.login()
        response = self.client.get(reverse("create_event"))
        self.assertContains(response, 'data-field="title"')
        # Rows that don't apply to a blank form are hidden with an inline style,
        # so no stylesheet can override it.
        self.assertContains(response, 'data-field="origin"\n               data-types="REQUEST RIDESHARE SOCIAL"\n               data-rides="PROVIDED"\n               style="display: none;"')

    def test_social_no_rides_hides_route_seats_and_price(self):
        form = EventForm(data=event_data(ride_setting=Event.NO_RIDES))
        hidden = {row["field"].name: row["hidden"] for row in form.rows}
        self.assertTrue(hidden["origin"])
        self.assertTrue(hidden["destination"])
        self.assertTrue(hidden["capacity"])
        self.assertTrue(hidden["price_per_person"])
        self.assertFalse(hidden["location"])

    def test_social_ride_provided_shows_pickup_seats_and_price(self):
        form = EventForm(data=event_data(ride_setting=Event.RIDE_PROVIDED))
        hidden = {row["field"].name: row["hidden"] for row in form.rows}
        self.assertFalse(hidden["origin"])
        self.assertFalse(hidden["capacity"])
        self.assertFalse(hidden["price_per_person"])
        self.assertTrue(hidden["destination"])

    def test_request_hides_location_and_seats(self):
        form = EventForm(data=ride_data())
        hidden = {row["field"].name: row["hidden"] for row in form.rows}
        self.assertTrue(hidden["location"])
        self.assertTrue(hidden["capacity"])
        self.assertFalse(hidden["destination"])

    def test_create_saves_social_event(self):
        self.login()
        self.client.post(reverse("create_event"), event_data(title="Brunch"))
        self.assertTrue(Event.objects.filter(title="Brunch", creator=self.user).exists())

    def test_detail_renders_for_each_type(self):
        self.login()
        for event in (self.social, self.ride, self.rideshare):
            response = self.client.get(reverse("event_detail", args=[event.id]))
            self.assertEqual(response.status_code, 200)
            self.assertContains(response, event.title)

    def test_social_detail_shows_location_and_ride_label(self):
        self.login()
        response = self.client.get(reverse("event_detail", args=[self.social.id]))
        self.assertContains(response, "Mods")
        self.assertContains(response, "Drivers welcome")
        self.assertContains(response, 'name="seats_offered"')

    def test_non_driver_event_has_no_seat_input(self):
        self.login()
        response = self.client.get(reverse("event_detail", args=[self.rideshare.id]))
        self.assertNotContains(response, 'name="seats_offered"')

    def test_rsvp_join_with_seats(self):
        self.login()
        url = reverse("event_rsvp", args=[self.social.id])
        self.client.post(url, {"action": "join", "seats_offered": 2})
        rsvp = Rsvp.objects.get(event=self.social, user=self.user)
        self.assertEqual(rsvp.seats_offered, 2)

    def test_rsvp_update_changes_seats(self):
        self.login()
        url = reverse("event_rsvp", args=[self.social.id])
        self.client.post(url, {"action": "join", "seats_offered": 1})
        self.client.post(url, {"action": "join", "seats_offered": 3})
        self.assertEqual(Rsvp.objects.get(event=self.social, user=self.user).seats_offered, 3)
        self.assertEqual(Rsvp.objects.count(), 1)

    def test_rsvp_leave_deletes(self):
        self.login()
        url = reverse("event_rsvp", args=[self.social.id])
        self.client.post(url, {"action": "join", "seats_offered": 0})
        self.client.post(url, {"action": "leave"})
        self.assertEqual(Rsvp.objects.count(), 0)

    def test_seats_ignored_when_event_takes_no_driver_offers(self):
        self.login()
        url = reverse("event_rsvp", args=[self.rideshare.id])
        self.client.post(url, {"action": "join", "seats_offered": 4})
        self.assertEqual(Rsvp.objects.get(event=self.rideshare).seats_offered, 0)

    def test_rsvp_requires_post(self):
        self.login()
        response = self.client.get(reverse("event_rsvp", args=[self.social.id]))
        self.assertEqual(response.status_code, 405)
        self.assertEqual(Rsvp.objects.count(), 0)
