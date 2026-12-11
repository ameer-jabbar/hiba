from urllib.parse import urlencode

from django.contrib.admin.views.decorators import staff_member_required
from django.core.paginator import Paginator
from django.db.models import Q
from django.db.models.aggregates import Max, Min, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from giving.forms.donors import DonorContactForm
from giving.models import Donor


def _format_address(donor):
    state_and_zip = " ".join(
        part for part in (donor.state.strip(), donor.zip_code.strip()) if part
    )
    parts = (
        donor.street_address.strip(),
        donor.city.strip(),
        state_and_zip,
        donor.country.strip(),
    )
    return ", ".join(part for part in parts if part)


def _directory_query(request, page_number=None):
    params = {
        field: request.GET.get(field, "").strip()
        for field in ("name", "email", "address")
    }
    page = (
        page_number if page_number is not None else request.GET.get("page", "").strip()
    )
    if page:
        params["page"] = page
    return urlencode({key: value for key, value in params.items() if value})


@staff_member_required(login_url="admin:login")
def donor_list(request):
    filters = {
        field: request.GET.get(field, "").strip()
        for field in ("name", "email", "address")
    }
    donors = Donor.objects.order_by("name", "email", "pk")
    if filters["name"]:
        donors = donors.filter(name__icontains=filters["name"])
    if filters["email"]:
        donors = donors.filter(email__icontains=filters["email"])
    if filters["address"]:
        address_query = (
            Q(street_address__icontains=filters["address"])
            | Q(city__icontains=filters["address"])
            | Q(state__icontains=filters["address"])
            | Q(zip_code__icontains=filters["address"])
            | Q(country__icontains=filters["address"])
        )
        donors = donors.filter(address_query)

    paginator = Paginator(donors, 25)
    page = paginator.get_page(request.GET.get("page"))
    donors = page.object_list
    for donor in donors:
        donor.email = (
            "NO EMAIL"
            if donor.email and "fake.email.replace.with.real.one" in donor.email.strip()
            else donor.email
        )
        donor.full_address = _format_address(donor)
    return render(
        request,
        "donor-list.html",
        {
            "donors": donors,
            "page": page,
            "filters": filters,
            "has_filters": any(filters.values()),
            "directory_query": _directory_query(request, page.number),
        },
    )


@staff_member_required(login_url="admin:login")
def donor_edit(request, donor_id):
    donor = get_object_or_404(Donor, pk=donor_id)
    directory_query = _directory_query(request)
    if request.method == "POST":
        form = DonorContactForm(request.POST, instance=donor)
        if form.is_valid():
            form.save()
            list_url = reverse("donor-list")
            if directory_query:
                list_url = f"{list_url}?{directory_query}"
            return redirect(list_url)
    else:
        form = DonorContactForm(instance=donor)

    return render(
        request,
        "donor-edit.html",
        {
            "donor": donor,
            "form": form,
            "directory_query": directory_query,
        },
    )


@staff_member_required(login_url="admin:login")
def donor_detail(request, donor_id):
    donor = get_object_or_404(Donor, pk=donor_id)
    donor.display_email = (
        "NO EMAIL"
        if donor.email and "fake.email.replace.with.real.one" in donor.email.strip()
        else donor.email
    )
    donor.full_address = _format_address(donor)
    transactions = donor.transactions.order_by("-transaction_date", "-pk")
    amounts = transactions.aggregate(
        total_amount=Sum("amount"),
        min_amount=Min("amount"),
        max_amount=Max("amount"),
    )

    total = amounts["total_amount"] or 0
    min_amount = amounts["min_amount"] or 0
    max_amount = amounts["max_amount"] or 0
    return render(
        request,
        "donor-detail.html",
        {
            "donor": donor,
            "transactions": transactions,
            "directory_query": _directory_query(request),
            "total": total,
            "min_amount": min_amount,
            "max_amount": max_amount,
        },
    )
