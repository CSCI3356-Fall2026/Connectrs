import os
from decimal import Decimal, InvalidOperation

from django import forms
from django.core.exceptions import ValidationError

# Same photo rules as event photos
from events.forms import MAX_PHOTO_BYTES, PHOTO_TYPES, _has_image_signature

from .models import Listing

MAX_PRICE = Decimal("9999.99")


class ListingForm(forms.ModelForm):

    # Text, not a number box, so "$12.50" and "12.50" both work
    price = forms.CharField(
        label="Price",
        help_text="Enter 0 to give it away for free.",
        widget=forms.TextInput(attrs={"inputmode": "decimal", "placeholder": "25.00"}),
    )

    class Meta:
        model = Listing

        fields = ["title", "category", "condition", "price", "description", "photo"]

        labels = {
            "description": "Description",
        }

        help_texts = {
            "description": "Size, edition, pickup spot, anything a buyer should know.",
            "photo": "Required. JPG, PNG, GIF, or WebP, 5 MB max.",
        }

        widgets = {
            "title": forms.TextInput(attrs={"maxlength": 100, "placeholder": "Intro to Microeconomics textbook"}),
            "description": forms.Textarea(attrs={"rows": 4, "maxlength": 2000, "placeholder": "Barely used, no highlighting. Pickup at Walsh."}),
            "photo": forms.ClearableFileInput(attrs={"accept": ".jpg,.jpeg,.png,.gif,.webp"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Every listing needs at least one photo. When editing, the current photo counts.
        self.fields["photo"].required = True
        self.fields["photo"].error_messages["required"] = "Add a photo of the item."
        # Show "25.00", not "Decimal('25.00')", when editing
        if self.instance.pk and not self.is_bound:
            self.initial["price"] = f"{self.instance.price:.2f}"

    def clean_title(self):
        title = self.cleaned_data.get("title", "").strip()
        if not title:
            raise ValidationError("Give your listing a title.")
        return title

    def clean_price(self):
        raw = (self.cleaned_data.get("price") or "").strip()
        if not raw:
            raise ValidationError("Enter a price, or 0 if it's free.")

        # Allow "$", commas, and spaces: "$1,200.00" and " 12.50 " both work
        cleaned = raw.replace("$", "").replace(",", "").replace(" ", "")

        try:
            value = Decimal(cleaned)
        except InvalidOperation:
            raise ValidationError("Enter a price like 5 or 12.50.")

        if not value.is_finite():
            raise ValidationError("Enter a price like 5 or 12.50.")
        if value < 0:
            raise ValidationError("Price can't be negative.")
        if value > MAX_PRICE:
            raise ValidationError(f"Price must be ${MAX_PRICE} or less.")
        if value != value.quantize(Decimal("0.01")):
            raise ValidationError("Use at most two decimal places, like 12.50.")

        return value.quantize(Decimal("0.01"))

    def clean_photo(self):
        photo = self.cleaned_data.get("photo")
        # Nothing new uploaded (or the existing photo kept)
        if not photo or not hasattr(photo, "content_type"):
            return photo

        kind = PHOTO_TYPES.get(os.path.splitext(photo.name.lower())[1])
        if kind is None:
            raise ValidationError("Upload a JPG, PNG, GIF, or WebP image.")
        if photo.size > MAX_PHOTO_BYTES:
            raise ValidationError("The photo must be 5 MB or smaller.")

        # Check the file's contents, not just its name
        head = photo.read(12)
        photo.seek(0)
        if not _has_image_signature(head, kind):
            raise ValidationError("That file isn't a valid image.")
        return photo