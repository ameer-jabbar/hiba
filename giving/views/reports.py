from django.contrib.admin.views.decorators import staff_member_required
from django.db.models.aggregates import Sum, Min, Max
from django.shortcuts import render
from django.urls import reverse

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
