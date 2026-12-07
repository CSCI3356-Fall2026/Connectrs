"""Home page: real stats for visitors, and signed-in students start at the welcome."""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from events.models import Event
from profiles.models import Profile

User = get_user_model()


class HomeTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("alex", password="pw")
        Profile.objects.create(user=self.user, class_year=2027, major="Economics")

    def test_visitors_see_hero_and_real_stats(self):
        Event.objects.create(
            title="Airport", description="d", event_type=Event.RIDESHARE, creator=self.user,
            date=timezone.localdate() + timedelta(days=1), time="09:00", origin="BC", destination="Logan",
        )
        response = self.client.get(reverse("home"))
        self.assertContains(response, "Ubers too expensive?")
        self.assertContains(response, "1 ride this week")
        self.assertContains(response, "1 upcoming event")
        self.assertContains(response, "1 verified student")
        self.assertNotContains(response, "XX")

    def test_signed_in_students_skip_the_hero(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("home"))
        self.assertNotContains(response, "Ubers too expensive?")
        self.assertContains(response, "Welcome back")

    def test_first_login_goes_to_profile_setup(self):
        new = User.objects.create_user("new", password="pw")
        self.client.force_login(new)
        self.assertRedirects(self.client.get(reverse("home")), reverse("profile"))

    def test_events_earlier_today_are_not_upcoming(self):
        now = timezone.localtime()
        if now.hour == 0:
            self.skipTest("No earlier time today to test with")
        Event.objects.create(
            title="Breakfast", description="d", event_type=Event.SOCIAL, creator=self.user,
            date=now.date(), time=now.replace(hour=0, minute=0).time(), location="Lower",
        )
        self.client.force_login(self.user)
        self.assertNotContains(self.client.get(reverse("home")), "Breakfast")
