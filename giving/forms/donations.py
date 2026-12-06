import calendar

from django import forms


class MonthlyDonorReportForm(forms.Form):
    month = forms.TypedChoiceField(
        choices=[(month, calendar.month_name[month]) for month in range(1, 13)],
        coerce=int,
    )
    year = forms.IntegerField(min_value=1, max_value=9999)
    is_recurring = forms.BooleanField(required=False, label="Recurring")
    is_one_time = forms.BooleanField(required=False, label="One-time")

    def clean(self):
        cleaned_data = super().clean()
        is_recurring = cleaned_data.get("is_recurring")
        is_one_time = cleaned_data.get("is_one_time")
        if is_recurring and is_one_time:
            self.add_error(
                "is_one_time", "Donation cannot be both recurring and one-time."
            )
        return cleaned_data


class DonationReportFilterForm(forms.Form):
    start_date = forms.DateField(
        required=False, widget=forms.DateInput(attrs={"type": "date"})
    )
    end_date = forms.DateField(
        required=False, widget=forms.DateInput(attrs={"type": "date"})
    )
    donor_name = forms.CharField(required=False, label="Donor name", max_length=200)
    email = forms.EmailField(required=False, label="Donor email", max_length=200)
    minimum_amount = forms.DecimalField(required=False, min_value=0, decimal_places=2)
    maximum_amount = forms.DecimalField(required=False, min_value=0, decimal_places=2)
    donation_type = forms.CharField(
        required=False, label="Donation type", max_length=100
    )
    is_recurring = forms.BooleanField(required=False, label="Recurring")
    is_one_time = forms.BooleanField(required=False, label="One-time")

    def clean(self):
        cleaned_data = super().clean()
        start_date = cleaned_data.get("start_date")
        end_date = cleaned_data.get("end_date")
        if start_date and end_date and start_date > end_date:
            self.add_error("end_date", "End date must be on or after the start date.")
        minimum = cleaned_data.get("minimum_amount")
        maximum = cleaned_data.get("maximum_amount")
        is_recurring = cleaned_data.get("is_recurring")
        is_one_time = cleaned_data.get("is_one_time")
        if minimum is not None and maximum is not None and minimum > maximum:
            self.add_error(
                "maximum_amount", "Maximum amount must be at least the minimum amount."
            )
        if is_recurring and is_one_time:
            self.add_error(
                "is_one_time", "Donation cannot be both recurring and one-time."
            )
        return cleaned_data
