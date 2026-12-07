"""Second major and copying the Google profile picture on first setup."""
import shutil
import tempfile
from unittest import mock

import requests
from allauth.socialaccount.models import SocialAccount
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from .forms import ProfileForm
from .google_photo import google_picture_url
from .models import Profile

User = get_user_model()
PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"0" * 32
GOOGLE_URL = "https://lh3.googleusercontent.com/a/photo=s96-c"


def fake_response(body=PNG_BYTES, content_type="image/png"):
    response = mock.Mock()
    response.headers = {"Content-Type": content_type}
    response.raw.read.return_value = body
    response.raise_for_status.return_value = None
    return response


class SecondMajorTests(TestCase):
    def form(self, **data):
        return ProfileForm({"class_year": 2027, "major": "Computer Science", **data})

    def test_second_major_is_optional(self):
        self.assertTrue(self.form().is_valid())

    def test_second_major_is_saved(self):
        form = self.form(second_major=" Economics ")
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["second_major"], "Economics")

    def test_second_major_must_differ(self):
        form = self.form(second_major="computer science")
        self.assertFalse(form.is_valid())
        self.assertIn("second_major", form.errors)

    def test_major_is_required(self):
        self.assertFalse(ProfileForm({"class_year": 2027, "major": ""}).is_valid())

    def test_both_majors_shown_on_profile(self):
        user = User.objects.create_user("alex", password="pw")
        Profile.objects.create(user=user, class_year=2027, major="Computer Science", second_major="Economics")
        self.client.force_login(user)
        self.assertContains(self.client.get(reverse("profile")), "Computer Science · Economics")


class GooglePhotoTests(TestCase):
    def setUp(self):
        self.media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.media)
        override = override_settings(MEDIA_ROOT=self.media)
        override.enable()
        self.addCleanup(override.disable)
        self.user = User.objects.create_user("new", email="new@bc.edu", password="pw")

    def link_google(self, picture=GOOGLE_URL):
        SocialAccount.objects.create(user=self.user, provider="google", uid="123",
                                     extra_data={"email": "new@bc.edu", "picture": picture})

    def set_up_profile(self, **extra):
        self.client.force_login(self.user)
        return self.client.post(reverse("profile"), {"class_year": 2027, "major": "Biology", **extra})

    @mock.patch("profiles.google_photo.requests.get")
    def test_first_setup_copies_google_picture(self, get):
        self.link_google()
        get.return_value = fake_response()
        self.set_up_profile()
        profile = Profile.objects.get(user=self.user)
        self.assertTrue(profile.photo.name.endswith(".png"))
        get.assert_called_once()

    @mock.patch("profiles.google_photo.requests.get")
    def test_later_edits_do_not_replace_the_photo(self, get):
        self.link_google()
        Profile.objects.create(user=self.user, class_year=2027, major="Biology")
        self.set_up_profile()
        get.assert_not_called()

    @mock.patch("profiles.google_photo.requests.get")
    def test_only_fetches_from_google(self, get):
        self.link_google(picture="https://evil.example.com/x.png")
        self.assertEqual(google_picture_url(self.user), "")
        self.set_up_profile()
        get.assert_not_called()
        self.assertFalse(Profile.objects.get(user=self.user).photo)

    @mock.patch("profiles.google_photo.requests.get")
    def test_bad_download_keeps_default_avatar(self, get):
        self.link_google()
        for response in (fake_response(body=b"not an image"), fake_response(content_type="text/html")):
            get.return_value = response
            Profile.objects.filter(user=self.user).delete()
            self.set_up_profile()
            self.assertFalse(Profile.objects.get(user=self.user).photo)
        get.side_effect = requests.ConnectionError
        Profile.objects.filter(user=self.user).delete()
        response = self.set_up_profile()
        self.assertRedirects(response, reverse("home"))
        self.assertFalse(Profile.objects.get(user=self.user).photo)

    def test_no_google_account_means_no_picture(self):
        self.assertEqual(google_picture_url(self.user), "")
