from django import forms

from .models import Club, ClubRequest

MAX_DOCUMENT_BYTES = 5 * 1024 * 1024
ALLOWED_DOCUMENT_TYPES = (".pdf", ".png", ".jpg", ".jpeg")


class ClubRequestForm(forms.ModelForm):

    class Meta:
        model = ClubRequest
        fields = ["club_name", "explanation", "document"]

        labels = {
            "club_name": "Club name",
            "explanation": "Anything else the admins should know",
            "document": "Proof of your role",
        }

        help_texts = {
            "document": "A PDF or image that shows you're on the eboard, like an email from the club's advisor or an eboard roster. Admins only. Deleted after a decision. 5 MB max.",
        }

        widgets = {
            "club_name": forms.TextInput(attrs={"maxlength": 100, "placeholder": "Boston College Computer Science Society"}),
            "explanation": forms.Textarea(attrs={"rows": 4, "placeholder": "Your role, what the club does, anything that helps the review."}),
            "document": forms.ClearableFileInput(attrs={"accept": ",".join(ALLOWED_DOCUMENT_TYPES)}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["document"].required = True
        self.fields["explanation"].required = False

    def clean_club_name(self):
        name = " ".join(self.cleaned_data["club_name"].split())
        if ClubRequest.objects.filter(
            club_name__iexact=name,
            status__in=[ClubRequest.PENDING, ClubRequest.APPROVED],
        ).exists():
            raise forms.ValidationError("A request for this club is already pending or approved.")
        if Club.objects.filter(name__iexact=name).exists():
            raise forms.ValidationError(
                "This club already has an account on Connectrs. Ask one of its managers to add you."
            )
        return name

    def clean_document(self):
        document = self.cleaned_data.get("document")
        if not document:
            raise forms.ValidationError("Upload proof of your role.")
        if not document.name.lower().endswith(ALLOWED_DOCUMENT_TYPES):
            raise forms.ValidationError("Upload a PDF, PNG, or JPG.")
        if document.size > MAX_DOCUMENT_BYTES:
            raise forms.ValidationError("The file must be 5 MB or smaller.")
        return document


class ClubDetailsForm(forms.ModelForm):

    class Meta:
        model = Club
        fields = ["bio", "photo"]
        labels = {"bio": "About the club (up to 500 characters)", "photo": "Club photo"}
        widgets = {
            "bio": forms.Textarea(attrs={"rows": 4, "maxlength": 500}),
            "photo": forms.ClearableFileInput(attrs={"accept": "image/*"}),
        }

    def clean_bio(self):
        bio = self.cleaned_data.get("bio", "").strip()
        if len(bio) > 500:
            raise forms.ValidationError("Keep the description to 500 characters or fewer.")
        return bio
