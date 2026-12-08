from django import forms

from .models import Report


class ReportForm(forms.ModelForm):
    also_block = forms.BooleanField(
        required=False, initial=True, label="Also block this student",
    )

    class Meta:
        model = Report
        fields = ["reason", "details"]
        labels = {"reason": "What happened?", "details": "Anything else we should know? (optional)"}
        widgets = {
            "reason": forms.RadioSelect,
            "details": forms.Textarea(attrs={"rows": 4, "maxlength": 1000}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["reason"].choices = Report.REASONS