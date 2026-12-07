import re

from django import forms
from .models import Interest, Profile

# Tags are lowercase-normalized for storage; displayed title-cased.
TAG_PATTERN = re.compile(r"^[a-z0-9][a-z0-9 \-]{0,38}$")
MAX_INTERESTS = 12
VENMO_PATTERN = re.compile(r"^[A-Za-z0-9_-]{5,30}$")
CASHAPP_PATTERN = re.compile(r"^[A-Za-z][A-Za-z0-9_]{1,19}$")


def normalize_tag(raw):
    return " ".join(raw.lower().split())


# Class year options, most-recent first (2030 down to 2027).
CLASS_YEAR_CHOICES = [('', 'Select year')] + [(y, y) for y in range(2030, 2026, -1)]


class ProfileForm(forms.ModelForm):
    remove_photo = forms.BooleanField(required=False, label='Remove current photo')

    # Interests: pick several from a dropdown, or add your own. The real widget
    # (a multi-select) is hidden and enhanced by JS; it stays usable without JS.
    interest_tags = forms.ModelMultipleChoiceField(
        queryset=Interest.objects.filter(category=Interest.INTEREST),
        required=False, label='Interests',
        widget=forms.SelectMultiple(attrs={'data-tag-existing': '', 'data-multiple': '1'}),
    )
    new_interest_tags = forms.CharField(
        required=False, label='Add your own interest',
        widget=forms.TextInput(attrs={'placeholder': 'Type a tag and press Enter'}),
    )

    # Class year is a dropdown limited to the current cohort range.
    class_year = forms.TypedChoiceField(
        choices=CLASS_YEAR_CHOICES, coerce=int, label='Class year',
    )

    # Music vibe: exactly one, chosen from a dropdown, or add your own.
    music_tag = forms.ModelChoiceField(
        queryset=Interest.objects.filter(category=Interest.MUSIC),
        required=False, label='Music vibe', empty_label='No preference',
        widget=forms.Select(attrs={'data-tag-existing': '', 'data-multiple': '0'}),
    )
    new_music_tag = forms.CharField(
        required=False, label='Add your own music vibe',
        widget=forms.TextInput(attrs={'placeholder': 'Type a vibe and press Enter'}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # The slider is optional; a missing value just means "not set".
        self.fields['conversation_level'].required = False
        # Pre-select what the profile already has.
        if self.instance and self.instance.pk:
            self.initial.setdefault(
                'interest_tags',
                list(self.instance.tags_in(Interest.INTEREST).values_list('pk', flat=True)),
            )
            music = self.instance.music_tag
            if music:
                self.initial.setdefault('music_tag', music.pk)

    def clean_photo(self):
        photo = self.cleaned_data.get('photo')
        if photo and hasattr(photo, 'image'):
            photo.name = 'profile.' + photo.image.format.lower()
        return photo

    class Meta:
        model = Profile
        fields = ['class_year', 'major', 'second_major', 'bio', 'photo', 'venmo_username', 'cashapp_tag',
                  'conversation_level', 'push_notifications', 'luggage_space_required']
        labels = {'venmo_username': 'Venmo username', 'cashapp_tag': 'Cash App $cashtag',
                  'class_year': 'Class year', 'major': 'Major',
                  'second_major': 'Second major (optional)',
                  'bio': 'About me (optional, up to 500 characters)', 'photo': 'Photo (optional)',
                  'conversation_level': 'Conversation level',
                  'push_notifications': 'Push notifications',
                  'luggage_space_required': 'Luggage space required'}
        help_texts = {
            'venmo_username': 'Optional. Riders on your rides use this to pay you.',
            'cashapp_tag': 'Optional. Your $cashtag, without the $.',
            'major': 'Your primary major.',
            'second_major': 'Only if you have a double major.',
            'push_notifications': 'Receive real-time ride updates, confirmations, and chat alerts.',
            'luggage_space_required': 'Show driver offerings with sufficient trunk space by default.',
        }
        widgets = {
            'major': forms.TextInput(attrs={'placeholder': 'Computer Science'}),
            'second_major': forms.TextInput(attrs={'placeholder': 'Economics'}),
            'venmo_username': forms.TextInput(attrs={'placeholder': 'your-venmo-name'}),
            'cashapp_tag': forms.TextInput(attrs={'placeholder': 'yourcashtag'}),
            'bio': forms.Textarea(attrs={'rows': 4}),
            'photo': forms.FileInput(attrs={'accept': 'image/*'}),
            # Rendered as a compact 1-5 slider (0 handled as "not set" in the template).
            'conversation_level': forms.NumberInput(
                attrs={'type': 'range', 'min': 1, 'max': 5, 'step': 1, 'class': 'convo-slider'}
            ),
        }

    def _clean_new_names(self, field_name, multiple):
        """Parse, validate and normalize comma-separated free-text tag(s)."""
        names = []
        for part in (self.cleaned_data.get(field_name) or '').split(','):
            name = normalize_tag(part)
            if not name:
                continue
            if not TAG_PATTERN.match(name):
                self.add_error(
                    field_name,
                    f"'{part.strip()}' isn't a valid tag. Use letters, numbers, "
                    "spaces, or hyphens, up to 38 characters."
                )
                continue
            if name not in names:
                names.append(name)
            if not multiple:
                break  # music vibe takes only one
        return names

    def clean_venmo_username(self):
        handle = self.cleaned_data.get('venmo_username', '').strip().lstrip('@')
        if handle and not VENMO_PATTERN.match(handle):
            raise forms.ValidationError(
                'Use 5 to 30 letters, numbers, hyphens or underscores.')
        return handle

    def clean_cashapp_tag(self):
        tag = self.cleaned_data.get('cashapp_tag', '').strip().lstrip('$')
        if tag and not CASHAPP_PATTERN.match(tag):
            raise forms.ValidationError(
                'Use 2 to 20 letters, numbers or underscores, starting with a letter.')
        return tag

    def clean_second_major(self):
        second = self.cleaned_data.get('second_major', '').strip()
        first = (self.cleaned_data.get('major') or '').strip()
        if second and second.lower() == first.lower():
            raise forms.ValidationError('Your second major should be different from your first.')
        return second

    def clean_conversation_level(self):
        # The slider sends 1-5; a blank (never touched) comes through as 0/None.
        level = self.cleaned_data.get('conversation_level')
        return level or Profile.CONVERSATION_UNSET

    def clean(self):
        data = super().clean()
        if data.get('remove_photo') and self.files.get('photo'):
            self.add_error('photo', 'Choose a new photo or remove the current one, not both.')

        # Interests: picked + newly typed, capped.
        data['_new_interests'] = self._clean_new_names('new_interest_tags', multiple=True)
        total = len(data.get('interest_tags') or []) + len(data['_new_interests'])
        if total > MAX_INTERESTS:
            self.add_error('new_interest_tags', f'Up to {MAX_INTERESTS} interests.')

        # Music: at most one, from the dropdown or a single typed value.
        data['_new_music'] = self._clean_new_names('new_music_tag', multiple=False)
        if data.get('music_tag') and data['_new_music']:
            self.add_error('new_music_tag', 'Pick an existing vibe or add one, not both.')
        return data

    def save(self, commit=True):
        profile = super().save(commit=commit)
        if commit:
            self.save_tags(profile)
        return profile

    def save_tags(self, profile):
        """Write interests (many) and music vibe (one) into the M2M field.
        Call after the profile has a primary key."""
        chosen = list(self.cleaned_data.get('interest_tags') or [])
        for name in self.cleaned_data.get('_new_interests', []):
            tag, _ = Interest.objects.get_or_create(category=Interest.INTEREST, name=name)
            chosen.append(tag)

        music = self.cleaned_data.get('music_tag')
        for name in self.cleaned_data.get('_new_music', []):
            music, _ = Interest.objects.get_or_create(category=Interest.MUSIC, name=name)
        if music:
            chosen.append(music)

        profile.interests.set(chosen)
