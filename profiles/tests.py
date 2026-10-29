from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from .models import Interest, Profile


class ProfileTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username='student')
        self.client.force_login(self.user)
        self.url = reverse('profile')

    def test_save_and_edit_own_profile(self):
        other = get_user_model().objects.create_user(username='other')
        other_profile = Profile.objects.create(user=other, class_year=2027, major='History')
        # First save creates the profile, so the view sends you home.
        response = self.client.post(self.url, {'class_year': 2028, 'major': 'Finance', 'second_major': 'Economics', 'user': other.pk})
        self.assertRedirects(response, reverse('home'))
        self.assertContains(self.client.get(self.url), 'Finance')
        # Editing an existing profile keeps you on the profile page.
        response = self.client.post(self.url, {'class_year': 2029, 'major': 'Biology', 'second_major': ''})
        self.assertRedirects(response, self.url)
        profile = Profile.objects.get(user=self.user)
        self.assertEqual(profile.major, 'Biology')
        self.assertEqual(profile.class_year, 2029)
        self.assertEqual(Profile.objects.filter(user=self.user).count(), 1)
        other_profile.refresh_from_db()
        self.assertEqual(other_profile.major, 'History')

    def test_set_interests_music_conversation_and_preferences(self):
        hiking, _ = Interest.objects.get_or_create(name='hiking', category=Interest.INTEREST)
        coffee, _ = Interest.objects.get_or_create(name='coffee', category=Interest.INTEREST)
        pop, _ = Interest.objects.get_or_create(name='pop', category=Interest.MUSIC)

        # Multiple interests, one music vibe, a conversation level, both prefs on.
        self.client.post(self.url, {
            'class_year': 2028, 'major': 'Finance', 'second_major': '',
            'interest_tags': [hiking.pk, coffee.pk],
            'music_tag': pop.pk,
            'conversation_level': 4,
            'push_notifications': 'on', 'luggage_space_required': 'on',
        })
        profile = Profile.objects.get(user=self.user)
        self.assertEqual(set(profile.interest_tags.values_list('pk', flat=True)),
                         {hiking.pk, coffee.pk})
        self.assertEqual(profile.music_tag, pop)
        self.assertEqual(profile.conversation_level, 4)
        self.assertEqual(profile.conversation_label, 'Chatty')
        self.assertTrue(profile.push_notifications)
        self.assertTrue(profile.luggage_space_required)

        # Clear everything on the next save.
        self.client.post(self.url, {
            'class_year': 2028, 'major': 'Finance', 'second_major': '',
        })
        profile.refresh_from_db()
        self.assertEqual(profile.interests.count(), 0)
        self.assertIsNone(profile.music_tag)
        self.assertEqual(profile.conversation_level, Profile.CONVERSATION_UNSET)
        self.assertFalse(profile.push_notifications)
        self.assertFalse(profile.luggage_space_required)

    def test_music_vibe_is_exclusive(self):
        rock, _ = Interest.objects.get_or_create(name='rock', category=Interest.MUSIC)
        self.client.post(self.url, {
            'class_year': 2028, 'major': 'Finance', 'second_major': '',
            'music_tag': rock.pk,
        })
        profile = Profile.objects.get(user=self.user)
        self.assertEqual(profile.tags_in(Interest.MUSIC).count(), 1)
        # Switching to a different vibe replaces, never accumulates.
        self.client.post(self.url, {
            'class_year': 2028, 'major': 'Finance', 'second_major': '',
            'new_music_tag': 'Indie',
        })
        profile.refresh_from_db()
        self.assertEqual(profile.tags_in(Interest.MUSIC).count(), 1)
        self.assertEqual(profile.music_tag.name, 'indie')

    def test_add_your_own_interest_creates_and_attaches(self):
        self.client.post(self.url, {
            'class_year': 2028, 'major': 'Finance', 'second_major': '',
            'new_interest_tags': 'Rock Climbing, Board Games',
        })
        profile = Profile.objects.get(user=self.user)
        names = set(profile.interests.values_list('name', flat=True))
        self.assertEqual(names, {'rock climbing', 'board games'})
        # Typing an existing name reuses the tag instead of duplicating it.
        Interest.objects.get_or_create(name='coffee', category=Interest.INTEREST)
        self.client.post(self.url, {
            'class_year': 2028, 'major': 'Finance', 'second_major': '',
            'new_interest_tags': 'Coffee',
        })
        self.assertEqual(Interest.objects.filter(name='coffee', category=Interest.INTEREST).count(), 1)

    def test_invalid_custom_tag_is_rejected(self):
        response = self.client.post(self.url, {
            'class_year': 2028, 'major': 'Finance', 'second_major': '',
            'new_interest_tags': '!!!',
        })
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context['form'].errors)
        self.assertFalse(Profile.objects.filter(user=self.user).exists())

    def test_interest_and_music_accessors(self):
        profile = Profile.objects.create(user=self.user, class_year=2027, major='CS')
        hiking, _ = Interest.objects.get_or_create(name='hiking', category=Interest.INTEREST)
        pop, _ = Interest.objects.get_or_create(name='pop', category=Interest.MUSIC)
        profile.interests.set([hiking, pop])
        self.assertEqual(list(profile.interest_tags), [hiking])
        self.assertEqual(profile.music_tag, pop)
        self.assertEqual(hiking.label, 'Hiking')

    def test_invalid_details_are_not_saved(self):
        for data in [
            {'class_year': '', 'major': ''},        # both required
            {'class_year': 10, 'major': 'History'},  # year not in the dropdown choices
            {'class_year': 2028, 'major': ''},       # major required
        ]:
            with self.subTest(data=data):
                response = self.client.post(self.url, data)
                self.assertEqual(response.status_code, 200)
                self.assertTrue(response.context['form'].errors)
                self.assertFalse(Profile.objects.filter(user=self.user).exists())

    def test_class_year_dropdown_rejects_years_outside_range(self):
        # The Select only offers 2027-2030; anything else is invalid.
        response = self.client.post(self.url, {'class_year': 2031, 'major': 'CS'})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context['form'].errors)
        # A valid year in range saves fine.
        self.client.post(self.url, {'class_year': 2030, 'major': 'CS & Math'})
        profile = Profile.objects.get(user=self.user)
        self.assertEqual(profile.class_year, 2030)
        self.assertEqual(profile.major, 'CS & Math')

    def test_signed_out_user_must_login(self):
        self.client.logout()
        response = self.client.get(self.url)
        self.assertRedirects(response, reverse('account_login') + '?next=' + self.url)
