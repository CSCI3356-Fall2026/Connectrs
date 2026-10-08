from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from .models import Profile


class ProfileTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username='student')
        self.client.force_login(self.user)
        self.url = reverse('profile')

    def test_save_and_edit_own_profile(self):
        other = get_user_model().objects.create_user(username='other')
        other_profile = Profile.objects.create(user=other, class_year=2027, major='History')
        response = self.client.post(self.url, {'class_year': 2028, 'major': 'Finance', 'second_major': 'Economics', 'user': other.pk})
        self.assertRedirects(response, self.url)
        self.assertContains(self.client.get(self.url), 'Finance')
        self.client.post(self.url, {'class_year': 2029, 'major': 'Biology', 'second_major': ''})
        profile = Profile.objects.get(user=self.user)
        self.assertEqual(profile.major, 'Biology')
        self.assertEqual(profile.class_year, 2029)
        self.assertEqual(Profile.objects.filter(user=self.user).count(), 1)
        other_profile.refresh_from_db()
        self.assertEqual(other_profile.major, 'History')

    def test_invalid_details_are_not_saved(self):
        for data in [
            {'class_year': '', 'major': ''},
            {'class_year': 10, 'major': 'History'},
            {'class_year': 2028, 'major': 'History', 'second_major': 'history'},
        ]:
            with self.subTest(data=data):
                response = self.client.post(self.url, data)
                self.assertEqual(response.status_code, 200)
                self.assertTrue(response.context['form'].errors)
                self.assertFalse(Profile.objects.filter(user=self.user).exists())

    def test_signed_out_user_must_login(self):
        self.client.logout()
        response = self.client.get(self.url)
        self.assertRedirects(response, reverse('account_login') + '?next=' + self.url)
