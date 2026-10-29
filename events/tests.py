from datetime import time, timedelta
from decimal import Decimal

import os
import shutil
import tempfile

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .forms import EventForm, MAX_PHOTO_BYTES
from .models import Event, Rsvp, Tag

PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"0" * 32
JPEG_BYTES = b"\xff\xd8\xff\xe0" + b"0" * 32


def photo(name="cover.png", content=PNG_BYTES, size=None):
    data = content if size is None else content + b"0" * size
    return SimpleUploadedFile(name, data)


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


def make_event(creator, **overrides):
    data = {
        "title": "Study break",
        "description": "d",
        "event_type": Event.SOCIAL,
        "date": future_date(),
        "time": time(18, 0),
        "location": "Mods",
        "ride_setting": Event.NO_RIDES,
        "creator": creator,
    }
    data.update(overrides)
    return Event.objects.create(**data)


def hidden_rows(form):
    return {row["field"].name: row["hidden"] for row in form.rows}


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

    def test_request_drops_location_and_ride_setting(self):
        form = EventForm(data=ride_data(location="Mods"))
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["location"], "")
        self.assertEqual(form.cleaned_data["ride_setting"], "")


class SocialRideSettingTests(TestCase):

    def test_no_rides_drops_route_and_price(self):
        form = EventForm(data=event_data(
            origin="Chestnut Hill", destination="Logan", price_per_person="5",
        ))
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["origin"], "")
        self.assertEqual(form.cleaned_data["destination"], "")
        self.assertIsNone(form.cleaned_data["price_per_person"])

    def test_drivers_welcome_clears_pickup(self):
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

    def test_no_rides_hides_route_and_price_but_not_capacity(self):
        hidden = hidden_rows(EventForm(data=event_data(ride_setting=Event.NO_RIDES)))
        self.assertTrue(hidden["origin"])
        self.assertTrue(hidden["destination"])
        self.assertTrue(hidden["price_per_person"])
        self.assertFalse(hidden["location"])
        self.assertFalse(hidden["capacity"])

    def test_ride_provided_shows_pickup_and_price(self):
        hidden = hidden_rows(EventForm(data=event_data(ride_setting=Event.RIDE_PROVIDED)))
        self.assertFalse(hidden["origin"])
        self.assertFalse(hidden["price_per_person"])
        self.assertTrue(hidden["destination"])

    def test_request_hides_location_but_shows_capacity(self):
        hidden = hidden_rows(EventForm(data=ride_data()))
        self.assertTrue(hidden["location"])
        self.assertFalse(hidden["capacity"])
        self.assertFalse(hidden["destination"])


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


class EventFormCapacityTests(TestCase):

    def test_capacity_allowed_on_every_type(self):
        for data in (
            ride_data(capacity="2"),
            ride_data(event_type=Event.RIDESHARE, capacity="3"),
            event_data(capacity="40"),
        ):
            form = EventForm(data=data)
            self.assertTrue(form.is_valid(), form.errors)

    def test_capacity_blank_means_no_limit(self):
        form = EventForm(data=event_data(capacity=""))
        self.assertTrue(form.is_valid(), form.errors)
        self.assertIsNone(form.cleaned_data["capacity"])

    def test_capacity_zero_rejected(self):
        form = EventForm(data=event_data(capacity="0"))
        self.assertFalse(form.is_valid())
        self.assertIn("capacity", form.errors)

    def test_capacity_over_max_rejected(self):
        form = EventForm(data=event_data(capacity="5000"))
        self.assertFalse(form.is_valid())
        self.assertIn("capacity", form.errors)


class EventFormTagTests(TestCase):

    def test_starter_tags_are_saved(self):
        user = User.objects.create_user("maker", password="pw-123456")
        form = EventForm(data=event_data(starter_tags=["food", "study"]))
        self.assertTrue(form.is_valid(), form.errors)
        event = form.save(commit=False)
        event.creator = user
        event.save()
        form.save_tags(event)
        self.assertEqual(sorted(t.name for t in event.tags.all()), ["food", "study"])

    def test_custom_tags_are_normalized(self):
        form = EventForm(data=event_data(custom_tags="  Board   Games , BRING a friend "))
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["tag_names"], ["board games", "bring a friend"])

    def test_duplicate_tags_merge(self):
        form = EventForm(data=event_data(starter_tags=["food"], custom_tags="Food, food"))
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["tag_names"], ["food"])

    def test_invalid_tag_characters_rejected(self):
        form = EventForm(data=event_data(custom_tags="bad!tag"))
        self.assertFalse(form.is_valid())
        self.assertIn("custom_tags", form.errors)

    def test_too_many_tags_rejected(self):
        form = EventForm(data=event_data(
            starter_tags=["food", "study", "sports", "music"],
            custom_tags="a, b, c",
        ))
        self.assertFalse(form.is_valid())
        self.assertIn("custom_tags", form.errors)

    def test_save_tags_reuses_existing_tags(self):
        user = User.objects.create_user("maker", password="pw-123456")
        Tag.objects.create(name="food")
        form = EventForm(data=event_data(starter_tags=["food"]))
        self.assertTrue(form.is_valid(), form.errors)
        event = form.save(commit=False)
        event.creator = user
        event.save()
        form.save_tags(event)
        self.assertEqual(Tag.objects.filter(name="food").count(), 1)


class EventViewTests(TestCase):

    def setUp(self):
        self.user = User.objects.create_user("student", password="pw-123456")
        self.social = make_event(self.user, ride_setting=Event.DRIVERS_WELCOME)
        self.ride = make_event(
            self.user, event_type=Event.REQUEST, location="", ride_setting="",
            origin="Chestnut Hill", destination="Logan", title="Airport run",
        )
        self.rideshare = make_event(
            self.user, event_type=Event.RIDESHARE, location="", ride_setting="",
            origin="Chestnut Hill", destination="Logan", capacity=3, title="Uber to Logan",
        )

    def login(self, user=None):
        self.client.force_login(user or self.user)

    def test_create_requires_login(self):
        response = self.client.post(reverse("create_event"), event_data())
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Event.objects.count(), 3)

    def test_create_page_renders(self):
        self.login()
        response = self.client.get(reverse("create_event"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'data-field="location"')
        self.assertContains(response, 'id="id_starter_tags"')
        self.assertContains(response, "<script>")

    def test_create_saves_social_event_with_tags(self):
        self.login()
        self.client.post(reverse("create_event"), event_data(
            title="Brunch", starter_tags=["food"], custom_tags="pancakes",
        ))
        event = Event.objects.get(title="Brunch")
        self.assertEqual(sorted(t.name for t in event.tags.all()), ["food", "pancakes"])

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

    def test_rsvp_requires_post(self):
        self.login()
        response = self.client.get(reverse("event_rsvp", args=[self.social.id]))
        self.assertEqual(response.status_code, 405)
        self.assertEqual(Rsvp.objects.count(), 0)

    def test_rsvp_join_with_seats(self):
        self.login()
        self.client.post(reverse("event_rsvp", args=[self.social.id]),
                         {"action": "join", "seats_offered": 2})
        rsvp = Rsvp.objects.get(event=self.social, user=self.user)
        self.assertEqual(rsvp.seats_offered, 2)
        self.assertEqual(rsvp.status, Rsvp.GOING)

    def test_rsvp_leave_deletes(self):
        self.login()
        url = reverse("event_rsvp", args=[self.social.id])
        self.client.post(url, {"action": "join", "seats_offered": 0})
        self.client.post(url, {"action": "leave"})
        self.assertEqual(Rsvp.objects.count(), 0)

    def test_seats_ignored_when_event_takes_no_driver_offers(self):
        self.login()
        self.client.post(reverse("event_rsvp", args=[self.rideshare.id]),
                         {"action": "join", "seats_offered": 4})
        self.assertEqual(Rsvp.objects.get(event=self.rideshare).seats_offered, 0)


class EventFilterTests(TestCase):

    def setUp(self):
        self.user = User.objects.create_user("filterer", password="pw-123456")
        today = timezone.localdate()
        self.today_event = make_event(self.user, title="Today thing", date=today)
        days_to_sunday = 6 - today.weekday()
        self.next_week_event = make_event(
            self.user, title="Far away thing", date=today + timedelta(days=days_to_sunday + 1),
        )
        self.past_event = make_event(self.user, title="Old thing", date=today - timedelta(days=5))
        self.food = make_event(self.user, title="Brunch", description="pancakes", date=today)
        self.food.tags.add(Tag.objects.create(name="food"))
        self.request = make_event(
            self.user, event_type=Event.REQUEST, location="", ride_setting="",
            origin="Chestnut Hill", destination="Logan", title="Airport run",
            date=today,
        )

    def titles(self, **params):
        response = self.client.get(reverse("events"), params)
        return sorted(e.title for e in response.context["events"])

    def test_default_shows_upcoming_only(self):
        self.assertNotIn("Old thing", self.titles())
        self.assertIn("Far away thing", self.titles())

    def test_all_dates_includes_past(self):
        self.assertIn("Old thing", self.titles(when="all"))

    def test_past_chip(self):
        self.assertEqual(self.titles(when="past"), ["Old thing"])

    def test_today_chip(self):
        self.assertEqual(self.titles(when="today"), ["Airport run", "Brunch", "Today thing"])

    def test_this_week_excludes_next_week(self):
        titles = self.titles(when="week")
        self.assertIn("Today thing", titles)
        self.assertNotIn("Far away thing", titles)
        self.assertNotIn("Old thing", titles)

    def test_type_filter(self):
        self.assertEqual(self.titles(type="request"), ["Airport run"])

    def test_search_matches_title(self):
        self.assertEqual(self.titles(q="brunch"), ["Brunch"])

    def test_search_matches_description(self):
        self.assertEqual(self.titles(q="pancake"), ["Brunch"])

    def test_search_matches_tag(self):
        self.assertEqual(self.titles(q="food"), ["Brunch"])

    def test_search_matches_route(self):
        self.assertEqual(self.titles(q="logan"), ["Airport run"])

    def test_tag_filter(self):
        self.assertEqual(self.titles(tag="food"), ["Brunch"])

    def test_filters_combine(self):
        self.assertEqual(self.titles(tag="food", type="social", when="today"), ["Brunch"])
        self.assertEqual(self.titles(tag="food", type="request"), [])

    def test_unknown_filter_values_fall_back(self):
        self.assertNotIn("Old thing", self.titles(when="bogus", type="bogus"))

    def test_tag_chips_listed(self):
        response = self.client.get(reverse("events"))
        self.assertContains(response, 'class="event-tag"')
        self.assertContains(response, "?tag=food")

    def test_chips_keep_other_filters(self):
        response = self.client.get(reverse("events"), {"tag": "food"})
        chips = response.context["date_chips"]
        today_chip = next(c for c in chips if c["label"] == "Today")
        self.assertIn("tag=food", today_chip["url"])
        self.assertIn("when=today", today_chip["url"])

    def test_empty_result_message(self):
        response = self.client.get(reverse("events"), {"q": "nothing matches this"})
        self.assertContains(response, "No events found")


class WaitlistTests(TestCase):

    def setUp(self):
        self.owner = User.objects.create_user("owner", password="pw-123456")
        self.a = User.objects.create_user("a", password="pw-123456")
        self.b = User.objects.create_user("b", password="pw-123456")
        self.c = User.objects.create_user("c", password="pw-123456")
        self.event = make_event(self.owner, capacity=1)
        self.url = reverse("event_rsvp", args=[self.event.id])

    def join(self, user, seats=0):
        self.client.force_login(user)
        self.client.post(self.url, {"action": "join", "seats_offered": seats})

    def leave(self, user):
        self.client.force_login(user)
        self.client.post(self.url, {"action": "leave"})

    def status(self, user):
        return Rsvp.objects.get(event=self.event, user=user).status

    def test_joins_as_going_when_room(self):
        self.join(self.a)
        self.assertEqual(self.status(self.a), Rsvp.GOING)

    def test_joins_waitlist_when_full(self):
        self.join(self.a)
        self.join(self.b)
        self.assertEqual(self.status(self.b), Rsvp.WAITLIST)

    def test_leaving_promotes_first_on_waitlist(self):
        self.join(self.a)
        self.join(self.b)
        self.join(self.c)
        self.leave(self.a)
        self.assertEqual(self.status(self.b), Rsvp.GOING)
        self.assertEqual(self.status(self.c), Rsvp.WAITLIST)

    def test_waitlisted_person_leaving_does_not_promote(self):
        self.join(self.a)
        self.join(self.b)
        self.join(self.c)
        self.leave(self.b)
        self.assertEqual(self.status(self.a), Rsvp.GOING)
        self.assertEqual(self.status(self.c), Rsvp.WAITLIST)

    def test_no_capacity_means_everyone_goes(self):
        self.event.capacity = None
        self.event.save()
        self.join(self.a)
        self.join(self.b)
        self.join(self.c)
        self.assertEqual(Rsvp.objects.filter(event=self.event, status=Rsvp.GOING).count(), 3)

    def test_updating_seats_while_going_keeps_status(self):
        self.join(self.a, seats=1)
        self.join(self.a, seats=3)
        rsvp = Rsvp.objects.get(event=self.event, user=self.a)
        self.assertEqual(rsvp.status, Rsvp.GOING)
        self.assertEqual(rsvp.seats_offered, 0)  # social with no rides: seats ignored

    def test_detail_page_shows_full_and_waitlist(self):
        self.join(self.a)
        self.join(self.b)
        self.client.force_login(self.c)
        response = self.client.get(reverse("event_detail", args=[self.event.id]))
        self.assertTrue(response.context["is_full"])
        self.assertContains(response, "1 of 1 going")
        self.assertContains(response, "Join waitlist")
        self.assertEqual([r.user for r in response.context["waitlist_rsvps"]], [self.b])

    def test_list_card_shows_full(self):
        self.join(self.a)
        response = self.client.get(reverse("events"))
        self.assertContains(response, "1 / 1 going")
        self.assertContains(response, "Full")


class EventPhotoTests(TestCase):

    def setUp(self):
        self.tmp_media = tempfile.mkdtemp()
        override = override_settings(MEDIA_ROOT=self.tmp_media)
        override.enable()
        self.addCleanup(override.disable)
        self.addCleanup(shutil.rmtree, self.tmp_media, True)
        self.student = User.objects.create_user("student", email="student@bc.edu", password="pw-123456")
        self.other = User.objects.create_user("other", email="other@bc.edu", password="pw-123456")

    def form(self, files=None, **overrides):
        data = event_data(**overrides)
        return EventForm(data=data, files=files or {}, user=self.student)

    def test_photo_is_optional_for_every_type(self):
        for data in (event_data(), ride_data(), ride_data(event_type=Event.RIDESHARE)):
            with self.subTest(event_type=data["event_type"]):
                form = self.form(**data)
                self.assertTrue(form.is_valid(), form.errors)

    def test_photo_accepted_for_every_type(self):
        cases = [
            event_data(),
            ride_data(),
            ride_data(event_type=Event.RIDESHARE),
        ]
        for data in cases:
            with self.subTest(event_type=data["event_type"]):
                form = EventForm(data=data, files={"photo": photo()}, user=self.student)
                self.assertTrue(form.is_valid(), form.errors)

    def test_jpeg_accepted(self):
        form = EventForm(data=event_data(), files={"photo": photo("a.jpg", JPEG_BYTES)}, user=self.student)
        self.assertTrue(form.is_valid(), form.errors)

    def test_non_image_extension_rejected(self):
        form = EventForm(data=event_data(), files={"photo": photo("virus.exe")}, user=self.student)
        self.assertFalse(form.is_valid())
        self.assertIn("photo", form.errors)

    def test_fake_image_contents_rejected(self):
        form = EventForm(
            data=event_data(),
            files={"photo": photo("fake.png", content=b"<script>alert(1)</script>")},
            user=self.student,
        )
        self.assertFalse(form.is_valid())
        self.assertIn("photo", form.errors)

    def test_oversized_photo_rejected(self):
        form = EventForm(
            data=event_data(),
            files={"photo": photo("big.png", size=MAX_PHOTO_BYTES)},
            user=self.student,
        )
        self.assertFalse(form.is_valid())
        self.assertIn("photo", form.errors)

    def test_create_view_saves_photo_privately(self):
        self.client.force_login(self.student)
        self.client.post(reverse("create_event"), {**event_data(), "photo": photo()})
        event = Event.objects.get(title="Test event")
        self.assertTrue(event.photo.name.startswith("event_photos/"))
        self.assertTrue(os.path.exists(os.path.join(self.tmp_media, event.photo.name)))

    def test_photo_endpoint_requires_sign_in(self):
        event = make_event(self.student, photo=photo_path_for_event(self.tmp_media))
        response = self.client.get(reverse("event_photo", args=[event.id]))
        self.assertEqual(response.status_code, 302)

    def test_signed_in_student_can_view_photo(self):
        event = make_event(self.student, photo=photo_path_for_event(self.tmp_media))
        self.client.force_login(self.other)
        response = self.client.get(reverse("event_photo", args=[event.id]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "image/png")

    def test_event_without_photo_returns_404(self):
        event = make_event(self.student)
        self.client.force_login(self.other)
        response = self.client.get(reverse("event_photo", args=[event.id]))
        self.assertEqual(response.status_code, 404)

    def test_photo_not_served_from_public_media_path(self):
        event = make_event(self.student, photo=photo_path_for_event(self.tmp_media))
        response = self.client.get("/private_media/" + event.photo.name)
        self.assertEqual(response.status_code, 404)

    def test_detail_shows_photo_to_signed_in_only(self):
        event = make_event(self.student, photo=photo_path_for_event(self.tmp_media))
        url = reverse("event_detail", args=[event.id])
        self.assertNotContains(self.client.get(url), 'class="event-photo"')
        self.client.force_login(self.other)
        self.assertContains(self.client.get(url), 'class="event-photo"')

    def test_feed_shows_photo_to_signed_in_only(self):
        make_event(self.student, photo=photo_path_for_event(self.tmp_media))
        self.assertNotContains(self.client.get(reverse("events")), 'class="event-photo"')
        self.client.force_login(self.other)
        self.assertContains(self.client.get(reverse("events")), 'class="event-photo"')


def photo_path_for_event(media_root):
    """Writes a real file under the test media folder and returns its name for an Event."""
    folder = os.path.join(media_root, "event_photos", "2026", "10")
    os.makedirs(folder, exist_ok=True)
    name = "event_photos/2026/10/test.png"
    with open(os.path.join(media_root, name), "wb") as f:
        f.write(PNG_BYTES)
    return name


class FullAndClaimedTests(TestCase):

    def setUp(self):
        self.creator = User.objects.create_user("creator", email="creator@bc.edu", password="pw-123456")
        self.driver = User.objects.create_user("driver", email="driver@bc.edu", password="pw-123456")
        self.passenger = User.objects.create_user("rider", email="rider@bc.edu", password="pw-123456")

    def test_ride_request_claimed_by_driver_with_seats(self):
        ride = make_event(self.creator, event_type=Event.REQUEST, location="", ride_setting="",
                          origin="Chestnut Hill", destination="Logan Airport")
        Rsvp.objects.create(event=ride, user=self.driver, status=Rsvp.GOING, seats_offered=2)
        self.assertEqual(ride.claimed_by, self.driver)

    def test_passenger_does_not_claim_ride(self):
        ride = make_event(self.creator, event_type=Event.REQUEST, location="", ride_setting="",
                          origin="Chestnut Hill", destination="Logan Airport")
        Rsvp.objects.create(event=ride, user=self.passenger, status=Rsvp.GOING, seats_offered=0)
        self.assertIsNone(ride.claimed_by)

    def test_waitlisted_driver_does_not_claim_ride(self):
        ride = make_event(self.creator, event_type=Event.REQUEST, location="", ride_setting="",
                          origin="Chestnut Hill", destination="Logan Airport")
        Rsvp.objects.create(event=ride, user=self.driver, status=Rsvp.WAITLIST, seats_offered=2)
        self.assertIsNone(ride.claimed_by)

    def test_only_ride_requests_get_claimed(self):
        social = make_event(self.creator, ride_setting=Event.DRIVERS_WELCOME)
        Rsvp.objects.create(event=social, user=self.driver, status=Rsvp.GOING, seats_offered=2)
        self.assertIsNone(social.claimed_by)

    def test_full_applies_to_every_type_with_capacity(self):
        social = make_event(self.creator, capacity=1)
        share = make_event(self.creator, event_type=Event.RIDESHARE, location="", ride_setting="",
                           origin="Chestnut Hill", destination="Logan Airport", capacity=1)
        ride = make_event(self.creator, event_type=Event.REQUEST, location="", ride_setting="",
                          origin="Chestnut Hill", destination="Logan Airport", capacity=1)
        for event in (social, share, ride):
            with self.subTest(event_type=event.event_type):
                self.assertFalse(event.is_full)
                Rsvp.objects.create(event=event, user=self.passenger, status=Rsvp.GOING)
                self.assertTrue(event.is_full)

    def test_no_capacity_is_never_full(self):
        event = make_event(self.creator)
        Rsvp.objects.create(event=event, user=self.passenger, status=Rsvp.GOING)
        self.assertFalse(event.is_full)

    def test_feed_shows_full_for_every_type(self):
        for event_type, extra in [
            (Event.SOCIAL, {"location": "Mods"}),
            (Event.RIDESHARE, {"origin": "Chestnut Hill", "destination": "Logan Airport"}),
            (Event.REQUEST, {"origin": "Chestnut Hill", "destination": "Logan Airport"}),
        ]:
            with self.subTest(event_type=event_type):
                ev = make_event(self.creator, title=f"Full {event_type}", event_type=event_type,
                                capacity=1, ride_setting="", **extra)
                Rsvp.objects.create(event=ev, user=self.passenger, status=Rsvp.GOING)
        response = self.client.get(reverse("events"))
        self.assertContains(response, 'class="event-full"', count=3)

    def test_feed_shows_claimed_driver_on_ride_request(self):
        ride = make_event(self.creator, title="Airport run", event_type=Event.REQUEST, location="",
                          ride_setting="", origin="Chestnut Hill", destination="Logan Airport")
        Rsvp.objects.create(event=ride, user=self.driver, status=Rsvp.GOING, seats_offered=3)
        response = self.client.get(reverse("events"))
        self.assertContains(response, "Claimed by driver")

    def test_detail_shows_full_and_claimed(self):
        ride = make_event(self.creator, event_type=Event.REQUEST, location="", ride_setting="",
                          origin="Chestnut Hill", destination="Logan Airport", capacity=1)
        Rsvp.objects.create(event=ride, user=self.driver, status=Rsvp.GOING, seats_offered=1)
        response = self.client.get(reverse("event_detail", args=[ride.id]))
        self.assertContains(response, "Claimed by driver")
        self.assertContains(response, 'class="event-full"')

    def test_social_event_has_no_claimed_badge(self):
        social = make_event(self.creator, title="Study night", ride_setting=Event.NO_RIDES)
        Rsvp.objects.create(event=social, user=self.driver, status=Rsvp.GOING, seats_offered=0)
        response = self.client.get(reverse("event_detail", args=[social.id]))
        self.assertNotContains(response, "Claimed by")
