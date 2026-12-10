from django.contrib.admin.views.decorators import staff_member_required
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import render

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
        },
    )
