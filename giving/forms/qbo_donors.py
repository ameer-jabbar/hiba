from django import forms


class QboDonorsCSVUploadForm(forms.Form):
    file = forms.FileField(
        label="QuickBook Donors CSV",
        help_text="Upload QuickBooks Donor export in CSV format.",
    )

    def clean_file(self):
        uploaded_file = self.cleaned_data["file"]
        if not uploaded_file.name.lower().endswith(".csv"):
            raise forms.ValidationError("Choose a .csv file.")
        return uploaded_file
