import csv
import io
from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from giving.exceptions.paypal import PayPalImportError
from giving.models import DonationTransaction, Donor
from giving.services.paypal import import_paypal_csv

HEADERS = [
    "Date",
    "Name",
    "Type",
    "Status",
    "Currency",
    "Gross",
    "Transaction ID",
    "From Email Address",
    "Contact Phone Number",
    "Subscription ID",
    "Direction",
]


def csv_content(*rows):
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(HEADERS)
    writer.writerows(rows)
    return output.getvalue()


def donation_row(
    transaction_id="TX-1",
    name="Sam Donor",
    email="sam@example.com",
    transaction_type="Donation",
    status="Completed",
    amount="25.00",
    date="01/15/2025",
    subscription_id="",
    phone="555-0100",
    direction="Incoming",
):
    return [
        date,
        name,
        transaction_type,
        status,
        "USD",
        amount,
        transaction_id,
        email,
        phone,
        subscription_id,
        direction,
    ]


class PayPalImportTests(TestCase):
    def test_imports_recurring_and_one_off_transactions_for_one_donor(self):
        content = csv_content(
            donation_row(transaction_id="ONCE", amount="15.00"),
            donation_row(
                transaction_id="MONTHLY",
                email="SAM@example.com",
                transaction_type="Subscription Payment",
                date="2025-02-15",
                subscription_id="I-SUBSCRIPTION",
            ),
        )

        result = import_paypal_csv(content.encode("utf-8-sig"))

        donor = Donor.objects.get()
        transactions = list(
            DonationTransaction.objects.order_by("paypal_transaction_id")
        )
        self.assertEqual(result.imported, 2)
        self.assertEqual(Donor.objects.count(), 1)
        self.assertEqual(donor.email, "sam@example.com")
        self.assertEqual([item.is_recurring for item in transactions], [True, False])
        self.assertEqual(transactions[0].amount, Decimal("25.00"))
        self.assertEqual(transactions[1].amount, Decimal("15.00"))

    def test_existing_duplicate_is_skipped_without_updating_donor_or_transaction(self):
        import_paypal_csv(csv_content(donation_row()).encode())
        content = csv_content(
            donation_row(
                name="Changed Name",
                email="changed@example.com",
                amount="not-an-amount",
                phone="555-9999",
            ),
            donation_row(
                transaction_id="TX-2", email="SAM@example.com", amount="10.00"
            ),
        )

        result = import_paypal_csv(content.encode())

        self.assertEqual(result.imported, 1)
        self.assertEqual(result.duplicates, 1)
        self.assertEqual(Donor.objects.count(), 1)
        self.assertEqual(Donor.objects.get().name, "Sam Donor")
        self.assertEqual(DonationTransaction.objects.count(), 2)

    def test_duplicate_transaction_id_within_file_is_only_imported_once(self):
        result = import_paypal_csv(
            csv_content(donation_row(), donation_row(amount="invalid")).encode()
        )

        self.assertEqual(result.imported, 1)
        self.assertEqual(result.duplicates, 1)
        self.assertEqual(DonationTransaction.objects.count(), 1)

    def test_invalid_eligible_row_rolls_back_the_entire_file(self):
        content = csv_content(
            donation_row(transaction_id="VALID"),
            donation_row(transaction_id="INVALID", amount="not-an-amount"),
        )

        with self.assertRaises(PayPalImportError):
            import_paypal_csv(content.encode())

        self.assertEqual(Donor.objects.count(), 0)
        self.assertEqual(DonationTransaction.objects.count(), 0)

    def test_skips_outgoing_non_completed_and_non_donation_activity(self):
        content = csv_content(
            donation_row(transaction_id="OUT", direction="Outgoing"),
            donation_row(transaction_id="PENDING", status="Pending"),
            donation_row(transaction_id="PAYMENT", transaction_type="Payment Sent"),
            donation_row(transaction_id="DONATION", amount="5.00"),
        )

        result = import_paypal_csv(content.encode())

        self.assertEqual(result.imported, 1)
        self.assertEqual(result.ignored, 3)
        self.assertEqual(
            DonationTransaction.objects.get().paypal_transaction_id, "DONATION"
        )

    def test_rejects_missing_donor_email_on_an_eligible_row(self):
        with self.assertRaisesRegex(PayPalImportError, "donor email is required"):
            import_paypal_csv(csv_content(donation_row(email="")).encode())
        self.assertEqual(Donor.objects.count(), 0)

    def test_rejects_unsupported_csv_headers(self):
        with self.assertRaisesRegex(
            PayPalImportError, "missing required PayPal columns"
        ):
            import_paypal_csv("Name,Email\nSam,sam@example.com".encode())


class PayPalUploadViewTests(TestCase):
    def setUp(self):
        self.url = reverse("paypal-import")

    def test_upload_requires_staff_access(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)

        user = get_user_model().objects.create_user(
            username="member", password="password"
        )
        self.client.force_login(user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)

    def test_staff_can_upload_csv(self):
        staff_user = get_user_model().objects.create_user(
            username="staff", password="password", is_staff=True
        )
        self.client.force_login(staff_user)
        upload = SimpleUploadedFile(
            "paypal.csv", csv_content(donation_row()).encode(), content_type="text/csv"
        )

        response = self.client.post(self.url, {"file": upload})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Imported 1 donation(s)")
        self.assertEqual(DonationTransaction.objects.count(), 1)


class DonationReportViewTests(TestCase):
    def setUp(self):
        self.url = reverse("donation-report")
        staff_user = get_user_model().objects.create_user(
            username="report-staff", password="password", is_staff=True
        )
        self.client.force_login(staff_user)
        amina = Donor.objects.create(name="Amina Noor", email="amina@example.com")
        bilal = Donor.objects.create(name="Bilal Khan", email="bilal@example.com")
        DonationTransaction.objects.create(
            donor=amina,
            paypal_transaction_id="REPORT-1",
            transaction_date="2025-01-15",
            amount="25.00",
            currency="USD",
            transaction_type="Donation",
        )
        DonationTransaction.objects.create(
            donor=bilal,
            paypal_transaction_id="REPORT-2",
            transaction_date="2025-02-15",
            amount="75.00",
            currency="USD",
            transaction_type="Donation",
        )

    def test_staff_can_filter_report_by_date_donor_and_amount(self):
        response = self.client.get(
            self.url,
            {
                "start_date": "2025-01-01",
                "end_date": "2025-01-31",
                "donor_name": "amina",
                "minimum_amount": "20.00",
                "maximum_amount": "30.00",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Amina Noor")
        self.assertNotContains(response, "Bilal Khan")
        self.assertContains(response, "USD 25.00")

    def test_invalid_filter_ranges_are_reported(self):
        response = self.client.get(
            self.url,
            {
                "start_date": "2025-02-01",
                "end_date": "2025-01-01",
                "minimum_amount": "80",
                "maximum_amount": "10",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "End date must be on or after the start date.")
        self.assertContains(
            response, "Maximum amount must be at least the minimum amount."
        )

    def test_report_can_sort_and_keep_filters_in_sort_links(self):
        response = self.client.get(
            self.url,
            {"donor_name": "", "sort": "donor__name"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertLess(
            response.content.index(b"Amina Noor"),
            response.content.index(b"Bilal Khan"),
        )
        self.assertContains(response, "sort=-donor__name")
        self.assertContains(response, 'aria-sort="ascending"')

    def test_invalid_sort_field_falls_back_to_date(self):
        response = self.client.get(self.url, {"sort": "donor__email;drop"})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "sort=transaction_date")

    def test_report_requires_staff_access(self):
        self.client.logout()
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 302)


class MonthlyDonorReportTests(TestCase):
    def setUp(self):
        self.url = reverse("monthly-donor-report")
        self.staff = get_user_model().objects.create_user(
            username="monthly-staff", password="password", is_staff=True
        )
        self.client.force_login(self.staff)
        self.donor = Donor.objects.create(name="Amina Noor", email="amina@example.com")
        self.other = Donor.objects.create(name="Bilal Khan", email="bilal@example.com")

    def transaction(self, donor, identifier, date, amount, currency="USD"):
        return DonationTransaction.objects.create(
            donor=donor,
            paypal_transaction_id=identifier,
            transaction_date=date,
            amount=amount,
            currency=currency,
            transaction_type="Donation",
        )

    def test_monthly_breakdown_and_currency_totals(self):
        self.transaction(self.donor, "M1", "2025-02-01", "10.00")
        self.transaction(self.donor, "M2", "2025-02-28", "20.00")
        self.transaction(self.donor, "M3", "2025-02-10", "5.00", "EUR")
        self.transaction(self.other, "M4", "2025-02-15", "7.00")
        self.transaction(self.other, "M5", "2025-03-01", "100.00")
        self.transaction(self.other, "M6", "2024-02-15", "200.00")
        response = self.client.get(self.url, {"month": 2, "year": 2025})
        self.assertContains(response, "Feb 1, 2025")
        self.assertContains(response, "Feb 28, 2025")
        self.assertContains(response, 'data-copy-name="Amina Noor"')
        self.assertContains(response, "Total: USD 30.00")
        self.assertContains(response, "Total: EUR 5.00")
        self.assertContains(response, "Total: USD 7.00")
        self.assertNotContains(response, "USD 100.00")
        self.assertNotContains(response, "USD 200.00")
        self.assertEqual(len(response.context["donors"]), 2)

    def test_invalid_and_empty_selection(self):
        response = self.client.get(self.url, {"month": 13, "year": 2025})
        self.assertContains(response, "Select a valid choice")
        self.assertEqual(response.context["donors"], [])
        response = self.client.get(self.url, {"month": 2, "year": ""})
        self.assertContains(response, "This field is required")
        response = self.client.get(self.url, {"month": 2, "year": 2025})
        self.assertContains(response, "No donations found for this month.")

    def test_requires_staff(self):
        self.client.logout()
        self.assertEqual(self.client.get(self.url).status_code, 302)
        user = get_user_model().objects.create_user(username="member-monthly")
        self.client.force_login(user)
        self.assertEqual(self.client.get(self.url).status_code, 302)

    def test_report_link_and_default_month(self):
        self.assertContains(self.client.get(reverse("donation-report")), self.url)
        response = self.client.get(self.url)
        self.assertTrue(response.context["form"].is_valid())


class DonorListViewTests(TestCase):
    def setUp(self):
        self.url = reverse("donor-list")
        staff_user = get_user_model().objects.create_user(
            username="donor-list-staff", password="password", is_staff=True
        )
        self.client.force_login(staff_user)

    def test_lists_every_donor_with_contact_details_and_full_address_in_order(self):
        Donor.objects.create(
            name="Zara Noor",
            email="zara@example.com",
            phone="555-0102",
            street_address="1 Main St",
            city="Springfield",
            state="CA",
            zip_code="90210",
            country="USA",
        )
        Donor.objects.create(
            name="Amina Noor",
            email="amina@example.com",
            phone="555-0101",
            street_address="2 Oak Ave",
            city="Oakland",
            state="NY",
            zip_code="10001",
            country="USA",
        )

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Amina Noor")
        self.assertContains(response, "amina@example.com")
        self.assertContains(response, "555-0101")
        self.assertContains(response, "2 Oak Ave, Oakland, NY 10001, USA")
        self.assertContains(response, "Zara Noor")
        self.assertContains(response, "zara@example.com")
        self.assertContains(response, "555-0102")
        self.assertContains(response, "1 Main St, Springfield, CA 90210, USA")
        self.assertLess(
            response.content.index(b"Amina Noor"),
            response.content.index(b"Zara Noor"),
        )
        self.assertEqual(len(response.context["donors"]), 2)

    def test_missing_contact_fields_show_a_dash_and_partial_address_omits_blanks(self):
        Donor.objects.create(name="No Address", email="no-address@example.com")
        Donor.objects.create(
            name="No Contact",
            email="no-contact@example.com",
            street_address="42 Elm St",
            country="USA",
        )

        response = self.client.get(self.url)

        self.assertContains(response, "42 Elm St, USA")
        self.assertEqual(response.content.count("—".encode()), 3)
        self.assertNotContains(response, ", ,")

    def test_empty_directory_has_an_empty_state(self):
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "No donors found.")
        self.assertContains(response, "0 donors found.")
        self.assertNotContains(response, 'aria-label="Donor pages"')

    def test_single_page_does_not_show_pagination_controls(self):
        Donor.objects.create(name="Amina Noor", email="amina@example.com")

        response = self.client.get(self.url)

        self.assertContains(response, "Showing 1–1 of 1 donors.")
        self.assertNotContains(response, 'aria-label="Donor pages"')

    def test_directory_paginates_in_order_and_shows_controls_for_first_middle_and_last_pages(
        self,
    ):
        donors = [
            Donor.objects.create(
                name=f"Donor {number:02}",
                email=f"donor{number:02}@example.com",
                phone=f"555-{number:04}",
            )
            for number in range(1, 53)
        ]

        first_page = self.client.get(self.url)
        self.assertContains(first_page, "Showing 1–25 of 52 donors.")
        self.assertContains(first_page, "Donor 01")
        self.assertContains(first_page, "Donor 25")
        self.assertNotContains(first_page, "Donor 26")
        self.assertContains(first_page, 'href="?page=2"')
        self.assertContains(first_page, 'href="?page=3"')
        self.assertNotContains(first_page, 'aria-label="Previous page"')

        middle_page = self.client.get(self.url, {"page": 2})
        self.assertContains(middle_page, "Showing 26–50 of 52 donors.")
        self.assertContains(middle_page, "Donor 26")
        self.assertContains(middle_page, "555-0026")
        self.assertContains(middle_page, "Donor 50")
        self.assertNotContains(middle_page, "Donor 25")
        self.assertNotContains(middle_page, "Donor 51")
        self.assertContains(middle_page, 'href="?page=1"')
        self.assertContains(middle_page, 'href="?page=3"')

        last_page = self.client.get(self.url, {"page": 3})
        self.assertContains(last_page, "Showing 51–52 of 52 donors.")
        self.assertContains(last_page, "Donor 51")
        self.assertContains(last_page, "Donor 52")
        self.assertNotContains(last_page, "Donor 50")
        self.assertNotContains(last_page, 'aria-label="Next page"')
        self.assertContains(last_page, 'href="?page=1"')
        self.assertEqual(list(middle_page.context["donors"]), donors[25:50])

    def test_invalid_page_values_fall_back_to_first_or_last_page(self):
        for number in range(1, 27):
            Donor.objects.create(
                name=f"Donor {number:02}", email=f"{number}@example.com"
            )

        response = self.client.get(self.url, {"page": "invalid"})
        self.assertContains(response, "Showing 1–25 of 26 donors.")
        self.assertContains(response, "Donor 01")

        response = self.client.get(self.url, {"page": "0"})
        self.assertContains(response, "Showing 26–26 of 26 donors.")
        self.assertContains(response, "Donor 26")

        response = self.client.get(self.url, {"page": "999"})
        self.assertContains(response, "Showing 26–26 of 26 donors.")
        self.assertContains(response, "Donor 26")

    def test_name_and_email_filters_match_partial_case_insensitive_values(self):
        matching = Donor.objects.create(
            name="Amina Noor", email="amina.noor@example.org"
        )
        Donor.objects.create(name="Bilal Khan", email="bilal@example.com")

        response = self.client.get(self.url, {"name": "MiNa"})
        self.assertEqual(list(response.context["donors"]), [matching])

        response = self.client.get(self.url, {"email": "EXAMPLE.ORG"})
        self.assertEqual(list(response.context["donors"]), [matching])

    def test_address_filter_matches_each_address_component(self):
        donor = Donor.objects.create(
            name="Amina Noor",
            email="amina@example.org",
            street_address="12 Maple Road",
            city="Pinecrest",
            state="Oregon",
            zip_code="97001",
            country="United States",
        )

        for value in ("maple", "PINE", "reg", "700", "states"):
            with self.subTest(value=value):
                response = self.client.get(self.url, {"address": value})
                self.assertEqual(list(response.context["donors"]), [donor])

    def test_filters_combine_and_ignore_blank_values(self):
        matching = Donor.objects.create(
            name="Ali Noor",
            email="ali@example.net",
            street_address="8 Maple Avenue",
        )
        Donor.objects.create(
            name="Ali Khan",
            email="ali@example.net",
            street_address="8 Oak Avenue",
        )
        Donor.objects.create(
            name="Amina Noor",
            email="amina@example.net",
            street_address="8 Maple Avenue",
        )

        response = self.client.get(
            self.url, {"name": "ali", "email": "example.net", "address": "maple"}
        )
        self.assertEqual(list(response.context["donors"]), [matching])

        response = self.client.get(
            self.url, {"name": " ", "email": "", "address": "  "}
        )
        self.assertEqual(len(response.context["donors"]), 3)

    def test_like_wildcard_characters_are_matched_literally(self):
        percent_name = Donor.objects.create(
            name="100% Giving", email="percent@example.org"
        )
        Donor.objects.create(name="100X Giving", email="other@example.org")
        underscore_name = Donor.objects.create(
            name="A_B Foundation", email="underscore@example.org"
        )
        Donor.objects.create(name="A1B Foundation", email="other2@example.org")

        response = self.client.get(self.url, {"name": "100%"})
        self.assertEqual(list(response.context["donors"]), [percent_name])

        response = self.client.get(self.url, {"name": "A_B"})
        self.assertEqual(list(response.context["donors"]), [underscore_name])

    def test_filtered_empty_state_is_specific_to_the_active_search(self):
        response = self.client.get(self.url, {"name": "missing"})

        self.assertContains(response, "No donors match these filters.")
        self.assertContains(response, 'value="missing"')

    def test_filtered_results_are_paginated_and_filters_are_preserved(self):
        for number in range(28):
            Donor.objects.create(
                name=f"Target Donor {number:02}",
                email=f"target{number:02}@target.test",
            )
        Donor.objects.create(name="Other Donor", email="other@target.test")
        Donor.objects.create(name="Target Outside", email="outside@example.org")

        response = self.client.get(
            self.url, {"name": "Target", "email": "target.test", "page": 2}
        )

        self.assertContains(response, "Showing 26–28 of 28 donors.")
        self.assertContains(response, "Target Donor 25")
        self.assertContains(response, "Target Donor 27")
        self.assertNotContains(response, "Target Donor 24")
        self.assertNotContains(response, "Other Donor")
        self.assertContains(
            response, 'href="?name=Target&amp;email=target.test&amp;page=1"'
        )
        self.assertContains(response, 'name="name" value="Target"')
        self.assertContains(response, 'name="email" value="target.test"')

    def test_donor_names_are_escaped(self):
        Donor.objects.create(name="<script>alert(1)</script>", email="safe@example.com")

        response = self.client.get(self.url)

        self.assertContains(response, "&lt;script&gt;alert(1)&lt;/script&gt;")
        self.assertNotContains(response, "<script>alert(1)</script>")

    def test_edit_link_preserves_active_filters_and_page(self):
        donors = [
            Donor.objects.create(
                name=f"Target {number:02}",
                email=f"target{number:02}@example.com",
                street_address="Maple Avenue",
            )
            for number in range(26)
        ]

        response = self.client.get(
            self.url, {"name": "Target", "address": "Avenue", "page": 2}
        )

        edit_url = reverse("donor-edit", args=[donors[25].pk])
        self.assertContains(
            response,
            f'href="{edit_url}?name=Target&amp;address=Avenue&amp;page=2"',
        )
        detail_url = reverse("donor-detail", args=[donors[25].pk])
        self.assertContains(
            response,
            f'href="{detail_url}?name=Target&amp;address=Avenue&amp;page=2"',
        )

    def test_list_requires_staff_access(self):
        self.client.logout()
        self.assertEqual(self.client.get(self.url).status_code, 302)

        user = get_user_model().objects.create_user(username="donor-list-member")
        self.client.force_login(user)
        self.assertEqual(self.client.get(self.url).status_code, 302)


class DonorDetailViewTests(TestCase):
    def setUp(self):
        self.donor = Donor.objects.create(
            name="Amina Noor",
            email="amina.fake.email.replace.with.real.one@example.com",
            phone="555-0101",
            street_address="1 Main St",
            city="Springfield",
            state="CA",
            zip_code="90210",
            country="USA",
        )
        self.url = reverse("donor-detail", args=[self.donor.pk])
        staff_user = get_user_model().objects.create_user(
            username="donor-detail-staff", is_staff=True
        )
        self.client.force_login(staff_user)

    def test_details_show_contact_and_all_transactions_newest_first(self):
        other_donor = Donor.objects.create(name="Bilal Khan", email="bilal@example.com")
        transactions = []
        for number in range(1, 28):
            transactions.append(
                DonationTransaction.objects.create(
                    donor=self.donor,
                    paypal_transaction_id=f"DETAIL-{number:02}",
                    transaction_date=date(2025, 2, 1) + timedelta(days=number - 1),
                    amount=Decimal("12.50"),
                    currency="USD",
                    transaction_type=(
                        "Subscription Payment" if number == 27 else "Donation"
                    ),
                    is_recurring=number == 27,
                    subscription_id="I-SUBSCRIPTION" if number == 27 else "",
                    donation_type="Zakat" if number == 27 else "",
                )
            )
        DonationTransaction.objects.create(
            donor=other_donor,
            paypal_transaction_id="OTHER-DONOR",
            transaction_date=date(2025, 3, 1),
            amount=Decimal("99.00"),
            currency="EUR",
            transaction_type="Donation",
        )

        response = self.client.get(
            self.url, {"name": "Amina", "address": "Main", "page": "2"}
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Amina Noor")
        self.assertContains(response, "NO EMAIL")
        self.assertNotContains(response, "fake.email.replace.with.real.one")
        self.assertContains(response, "555-0101")
        self.assertContains(response, "1 Main St, Springfield, CA 90210, USA")
        self.assertContains(response, "27 transactions.")
        self.assertContains(response, "DETAIL-27")
        self.assertContains(response, "12.50 USD")
        self.assertContains(response, "Subscription Payment")
        self.assertContains(response, "Zakat")
        self.assertContains(response, "I-SUBSCRIPTION")
        self.assertContains(response, "Yes")
        self.assertNotContains(response, "OTHER-DONOR")
        self.assertEqual(
            list(response.context["transactions"]),
            list(reversed(transactions)),
        )
        self.assertContains(
            response,
            f'href="{reverse("donor-list")}?name=Amina&amp;address=Main&amp;page=2"',
        )
        self.assertContains(
            response,
            f'href="{reverse("donor-edit", args=[self.donor.pk])}?name=Amina&amp;address=Main&amp;page=2"',
        )

    def test_missing_contact_fields_and_empty_transaction_history(self):
        donor = Donor.objects.create(name="Empty Donor", email="empty@example.com")

        response = self.client.get(reverse("donor-detail", args=[donor.pk]))

        self.assertContains(response, "Empty Donor")
        self.assertContains(response, "empty@example.com")
        self.assertContains(response, "No donation transactions found for this donor.")
        self.assertContains(response, "0 transactions.")
        self.assertContains(response, "—")

    def test_donor_and_transaction_values_are_html_escaped(self):
        self.donor.name = "<script>alert(1)</script>"
        self.donor.save()
        DonationTransaction.objects.create(
            donor=self.donor,
            paypal_transaction_id="<TX-ESCAPED>",
            transaction_date=date(2025, 1, 1),
            amount=Decimal("1.00"),
            currency="USD",
            transaction_type="Donation",
        )

        response = self.client.get(self.url)

        self.assertContains(response, "&lt;script&gt;alert(1)&lt;/script&gt;")
        self.assertContains(response, "&lt;TX-ESCAPED&gt;")
        self.assertNotContains(response, "<script>alert(1)</script>")

    def test_missing_donor_returns_not_found_and_page_requires_staff(self):
        missing_url = reverse(
            "donor-detail", args=["00000000-0000-0000-0000-000000000000"]
        )
        self.assertEqual(self.client.get(missing_url).status_code, 404)

        self.client.logout()
        self.assertEqual(self.client.get(self.url).status_code, 302)
        member = get_user_model().objects.create_user(username="donor-detail-member")
        self.client.force_login(member)
        self.assertEqual(self.client.get(self.url).status_code, 302)


class DonorEditViewTests(TestCase):
    def setUp(self):
        self.donor = Donor.objects.create(
            name="Amina Noor",
            email="amina.fake.email.replace.with.real.one@example.com",
            phone="555-0101",
            company_name="Original company",
            street_address="1 Main St",
            city="Springfield",
            state="CA",
            zip_code="90210",
            country="USA",
            notes="Original notes",
            note="Original legacy note",
        )
        self.url = reverse("donor-edit", args=[self.donor.pk])
        staff_user = get_user_model().objects.create_user(
            username="donor-edit-staff", password="password", is_staff=True
        )
        self.client.force_login(staff_user)

    def test_get_shows_stored_email_and_does_not_save(self):
        response = self.client.get(self.url, {"name": "Amina", "page": "2"})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.context["form"].initial["email"],
            "amina.fake.email.replace.with.real.one@example.com",
        )
        self.assertContains(
            response,
            'value="amina.fake.email.replace.with.real.one@example.com"',
        )
        self.assertNotContains(response, "NO EMAIL")
        self.assertContains(
            response,
            f'href="{reverse("donor-list")}?name=Amina&amp;page=2"',
        )
        self.donor.refresh_from_db()
        self.assertEqual(
            self.donor.email, "amina.fake.email.replace.with.real.one@example.com"
        )

    def test_post_updates_contact_fields_and_preserves_other_donor_data(self):
        response = self.client.post(
            f"{self.url}?name=Amina&page=2",
            {
                "email": "amina.updated@example.org",
                "phone": "555-0199",
                "street_address": "20 New Street",
                "city": "Portland",
                "state": "OR",
                "zip_code": "97201",
                "country": "United States",
                "name": "Changed name",
                "company_name": "Changed company",
                "notes": "Changed notes",
                "note": "Changed legacy note",
            },
        )

        self.assertRedirects(
            response,
            f'{reverse("donor-list")}?name=Amina&page=2',
            fetch_redirect_response=False,
        )
        self.donor.refresh_from_db()
        self.assertEqual(self.donor.email, "amina.updated@example.org")
        self.assertEqual(self.donor.phone, "555-0199")
        self.assertEqual(self.donor.street_address, "20 New Street")
        self.assertEqual(self.donor.city, "Portland")
        self.assertEqual(self.donor.state, "OR")
        self.assertEqual(self.donor.zip_code, "97201")
        self.assertEqual(self.donor.country, "United States")
        self.assertEqual(self.donor.name, "Amina Noor")
        self.assertEqual(self.donor.company_name, "Original company")
        self.assertEqual(self.donor.notes, "Original notes")
        self.assertEqual(self.donor.note, "Original legacy note")

    def test_invalid_email_keeps_entered_values_without_saving(self):
        response = self.client.post(
            self.url,
            {
                "email": "not-an-email",
                "phone": "555-9999",
                "street_address": "New Street",
                "city": "Portland",
                "state": "OR",
                "zip_code": "97201",
                "country": "USA",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].errors["email"])
        self.assertEqual(response.context["form"]["phone"].value(), "555-9999")
        self.assertContains(response, "Enter a valid email address.")
        self.donor.refresh_from_db()
        self.assertEqual(
            self.donor.email, "amina.fake.email.replace.with.real.one@example.com"
        )
        self.assertEqual(self.donor.phone, "555-0101")

    def test_optional_phone_and_address_fields_can_be_cleared(self):
        response = self.client.post(
            self.url,
            {
                "email": "amina.updated@example.org",
                "phone": "",
                "street_address": "",
                "city": "",
                "state": "",
                "zip_code": "",
                "country": "",
            },
        )

        self.assertRedirects(
            response, reverse("donor-list"), fetch_redirect_response=False
        )
        self.donor.refresh_from_db()
        self.assertEqual(self.donor.phone, "")
        self.assertEqual(self.donor.street_address, "")
        self.assertEqual(self.donor.city, "")
        self.assertEqual(self.donor.state, "")
        self.assertEqual(self.donor.zip_code, "")
        self.assertEqual(self.donor.country, "")

    def test_missing_donor_returns_not_found(self):
        missing_url = reverse(
            "donor-edit", args=["00000000-0000-0000-0000-000000000000"]
        )

        self.assertEqual(self.client.get(missing_url).status_code, 404)

    def test_edit_requires_staff_access_for_get_and_post(self):
        self.client.logout()
        self.assertEqual(self.client.get(self.url).status_code, 302)
        self.assertEqual(
            self.client.post(
                self.url, {"email": "unauthorized@example.com"}
            ).status_code,
            302,
        )

        member = get_user_model().objects.create_user(username="donor-edit-member")
        self.client.force_login(member)
        self.assertEqual(self.client.get(self.url).status_code, 302)
        self.assertEqual(
            self.client.post(
                self.url, {"email": "unauthorized@example.com"}
            ).status_code,
            302,
        )
        self.donor.refresh_from_db()
        self.assertEqual(
            self.donor.email, "amina.fake.email.replace.with.real.one@example.com"
        )
