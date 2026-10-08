from django import forms
from .models import Profile


class ProfileForm(forms.ModelForm):
    class Meta:
        model = Profile
        fields = ['class_year', 'major', 'second_major']
        labels = {'class_year': 'Class year', 'major': 'Major', 'second_major': 'Second major (optional)'}
        widgets = {'class_year': forms.NumberInput(attrs={'min': 1900, 'max': 2100})}

    def clean(self):
        data = super().clean()
        major = data.get('major', '')
        second = data.get('second_major', '')
        if second and major.casefold() == second.casefold():
            self.add_error('second_major', 'Enter a different major or leave this blank.')
        return data
