import csv
import io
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
        self.assertContains(response, "aria-sort=\"ascending\"")

    def test_invalid_sort_field_falls_back_to_date(self):
        response = self.client.get(self.url, {"sort": "donor__email;drop"})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "sort=transaction_date")

    def test_report_requires_staff_access(self):
        self.client.logout()
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 302)
