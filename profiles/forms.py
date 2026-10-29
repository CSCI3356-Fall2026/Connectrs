from django import forms
from .models import Profile


class ProfileForm(forms.ModelForm):
    remove_photo = forms.BooleanField(required=False, label='Remove current photo')

    def clean_photo(self):
        photo = self.cleaned_data.get('photo')
        if photo and hasattr(photo, 'image'):
            photo.name = 'profile.' + photo.image.format.lower()
        return photo

    class Meta:
        model = Profile
        fields = ['class_year', 'major', 'second_major', 'bio', 'photo']
        labels = {'class_year': 'Class year', 'major': 'Major', 'second_major': 'Second major (optional)',
                  'bio': 'About me (optional, up to 500 characters)', 'photo': 'Photo (optional)'}
        widgets = {'class_year': forms.NumberInput(attrs={'min': 1900, 'max': 2100}),
                   'bio': forms.Textarea(attrs={'rows': 4}),
                   'photo': forms.FileInput(attrs={'accept': 'image/*'})}

    def clean(self):
        data = super().clean()
        major = data.get('major', '')
        second = data.get('second_major', '')
        if second and major.casefold() == second.casefold():
            self.add_error('second_major', 'Enter a different major or leave this blank.')
        if data.get('remove_photo') and self.files.get('photo'):
            self.add_error('photo', 'Choose a new photo or remove the current one, not both.')
        return data
