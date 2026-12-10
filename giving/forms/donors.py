from django import forms

from giving.models import Donor


class DonorContactForm(forms.ModelForm):
    class Meta:
        model = Donor
        fields = (
            "email",
            "phone",
            "street_address",
            "city",
            "state",
            "zip_code",
            "country",
        )