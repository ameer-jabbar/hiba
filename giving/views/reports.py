from django.contrib.admin.views.decorators import staff_member_required
from django.shortcuts import render

from giving.forms.donations import DonationReportFilterForm
from giving.models import DonationTransaction


@staff_member_required(login_url="admin:login")
def donation_report(request):
    form = DonationReportFilterForm(request.GET or None)
    transactions = DonationTransaction.objects.select_related("donor").all()
    if form.is_valid():
        filters = form.cleaned_data
        if filters["start_date"]:
            transactions = transactions.filter(
                transaction_date__gte=filters["start_date"]
            )
        if filters["end_date"]:
            transactions = transactions.filter(
                transaction_date__lte=filters["end_date"]
            )
        if filters["donor_name"]:
            transactions = transactions.filter(
                donor__name__icontains=filters["donor_name"]
            )
        if filters["minimum_amount"] is not None:
            transactions = transactions.filter(amount__gte=filters["minimum_amount"])
        if filters["maximum_amount"] is not None:
            transactions = transactions.filter(amount__lte=filters["maximum_amount"])
        if filters["donation_type"]:
            transactions = transactions.filter(
                donation_type__icontains=filters["donation_type"]
            )
        if filters["is_recurring"]:
            transactions = transactions.filter(is_recurring=True)
        if filters["is_one_time"]:
            transactions = transactions.filter(is_recurring=False)
    return render(request, "report.html", {"form": form, "transactions": transactions})
