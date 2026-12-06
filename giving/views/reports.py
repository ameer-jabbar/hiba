from django.contrib.admin.views.decorators import staff_member_required
from django.db.models.aggregates import Max, Min, Sum
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone

from giving.forms.donations import (DonationReportFilterForm,
                                    MonthlyDonorReportForm)
from giving.models import DonationTransaction


@staff_member_required(login_url="admin:login")
def monthly_donor_report(request):
    today = timezone.localdate()
    form = MonthlyDonorReportForm(
        request.GET if request.GET else {"month": today.month, "year": today.year}
    )
    donors = []
    if form.is_valid():
        transactions = (
            DonationTransaction.objects.select_related("donor")
            .filter(
                transaction_date__year=form.cleaned_data["year"],
                transaction_date__month=form.cleaned_data["month"],
            )
            .order_by(
                "donor__name", "donor__email", "donor_id", "transaction_date", "id"
            )
        )

        if form.cleaned_data["is_recurring"]:
            transactions = transactions.filter(is_recurring=True)
        if form.cleaned_data["is_one_time"]:
            transactions = transactions.filter(is_recurring=False)

        for transaction in transactions:
            if not donors or donors[-1]["donor"].pk != transaction.donor_id:
                donors.append(
                    {"donor": transaction.donor, "transactions": [], "totals": {}}
                )
            group = donors[-1]
            group["transactions"].append(transaction)
            group["totals"].setdefault(transaction.currency, 0)
            group["totals"][transaction.currency] += transaction.amount

    return render(
        request, "monthly-donor-report.html", {"form": form, "donors": donors}
    )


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
        if filters["email"]:
            transactions = transactions.filter(donor__email__icontains=filters["email"])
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

    sortable_columns = (
        ("Date", "transaction_date"),
        ("Donor", "donor__name"),
        ("Email", "donor__email"),
        ("Amount", "amount"),
        ("Type", "donation_type"),
        ("Frequency", "is_recurring"),
    )
    sort_fields = {field for _, field in sortable_columns}
    sort = request.GET.get("sort", "-transaction_date")
    if sort.lstrip("-") not in sort_fields:
        sort = "-transaction_date"
    transactions = transactions.order_by(sort)

    amounts = transactions.aggregate(
        total_amount=Sum("amount"),
        min_amount=Min("amount"),
        max_amount=Max("amount"),
    )

    total = amounts["total_amount"] or 0
    min_amount = amounts["min_amount"] or 0
    max_amount = amounts["max_amount"] or 0

    sort_links = []
    for label, field in sortable_columns:
        if sort.lstrip("-") == field:
            direction = "" if sort.startswith("-") else "-"
        else:
            direction = ""
        query = request.GET.copy()
        query["sort"] = f"{direction}{field}"
        sort_links.append(
            {
                "label": label,
                "url": f"{reverse('donation-report')}?{query.urlencode()}",
                "aria_sort": (
                    ("descending" if sort == f"-{field}" else "ascending")
                    if sort.lstrip("-") == field
                    else "none"
                ),
            }
        )
    return render(
        request,
        "donations-report.html",
        {
            "form": form,
            "transactions": transactions,
            "total": total,
            "min_amount": min_amount,
            "max_amount": max_amount,
            "sort_links": sort_links,
        },
    )
