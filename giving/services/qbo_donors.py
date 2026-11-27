import csv
import io
import logging
import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError
from django.db import transaction

from giving.dto.qbo_donors import QboDonorEntry, QboDonorImportResult
from giving.exceptions.qbo_donors import QboDonorImportError
from giving.models import Donor
from giving.utils.common import column_map, row_value

log = logging.getLogger(__name__)


FIELD_ALIASES = {
    "name": ("name", "payer name", "from name"),
    "company_name": ("company name", "company"),
    "street_address": ("street address", "street"),
    "city": ("city",),
    "state": ("state",),
    "country": ("country",),
    "zip": ("zip", "zip code"),
    "phone": ("contact phone number", "phone number", "phone"),
    "email": ("from email address", "payer email", "sender email", "email"),
    "frequency": ("frequency",),
    "amount": ("gross", "amount", "amount2"),
    "pledge_date": ("pledge date",),
}
REQUIRED_FIELDS = ("name",)
UPDATABLE_FIELDS = [
    "street_address",
    "city",
    "state",
    "country",
    "zip_code",
    "phone",
    "frequency",
    "amount",
]

PHONE_NUMBER_PATTERN = re.compile(r"\d{3}\.\d{3}\.\d{4}")
PHONE_ALT_PATTERN = re.compile(r"\((\d{3})\)[ -.]+(\d{3})[ -.]+(\d{4})")
PHONE_ALT_PATTERN_2 = re.compile(r"(\d{3})[ -.]+(\d{7})")


def _parse_date(value, row_number) -> date | None:
    if not value:
        return None

    value = value.strip()
    try:
        return date.fromisoformat(value)
    except ValueError:
        pass

    for date_format in ("%m/%d/%Y", "%m/%d/%y", "%d %b %Y", "%B %d, %Y"):
        try:
            return datetime.strptime(value, date_format).date()
        except ValueError:
            continue
    raise QboDonorImportError(
        f"Row {row_number}: unsupported transaction date {value!r}."
    )


def _parse_amount(value, row_number) -> Decimal:
    if not value:
        return Decimal("0.00")

    try:
        amount = Decimal(value.strip().replace(",", "").replace("$", ""))
    except (InvalidOperation, AttributeError):
        raise QboDonorImportError(
            f"Row {row_number}: invalid gross amount {value!r}."
        ) from None
    if (
        not amount.is_finite()
        or amount.as_tuple().exponent < -2
        or amount.adjusted() > 9
    ):
        raise QboDonorImportError(
            f"Row {row_number}: gross amount must be positive with at most two decimals."
        )
    return amount


def _parse_phone(phone_num, row_number) -> str:
    """Check the format of a phone number. If it matches the pattern, return it as is. Otherwise,
    normalize it into a string of digits in this format: XXX.XXX.XXXX"""
    if not phone_num:
        return ""

    # Check if the phone number is already in the expected format
    if PHONE_NUMBER_PATTERN.match(phone_num):
        return phone_num

    if groups := PHONE_ALT_PATTERN.match(phone_num):
        return f"{groups[1]}.{groups[2]}.{groups[3]}"

    if groups := PHONE_ALT_PATTERN_2.match(phone_num):
        return f"{groups[1]}.{groups[2][0:3]}.{groups[2][3:]}"

    # Remove any non-digit characters
    just_numbers = (
        phone_num.replace("-", ".")
        .replace("(", "")
        .replace(")", ".")
        .replace(" ", "")
        .strip()
    )

    # If the phone number is already in the expected format, return it
    if PHONE_NUMBER_PATTERN.match(just_numbers):
        return just_numbers

    # Split the phone number into groups of three digits
    numbers = just_numbers.split(".")
    if len(numbers) == 3:
        return f"{numbers[0]}.{numbers[1]}.{numbers[2]}"
    elif len(numbers) == 1:
        one_number = numbers[0]
        return f"{one_number[0:3]}.{one_number[3:6]}.{one_number[6:]}"
    else:
        raise QboDonorImportError(
            f"Row {row_number}: phone number is in unexpected format ({phone_num})"
        )


def _validated_donor(row, columns, row_number):
    name = row_value(row, columns, "name")
    company_name = row_value(row, columns, "company_name")
    street_address = row_value(row, columns, "street_address")
    city = row_value(row, columns, "city")
    state = row_value(row, columns, "state")
    zip_code = row_value(row, columns, "zip_code")
    country = row_value(row, columns, "country")
    phone = _parse_phone(row_value(row, columns, "phone"), row_number)
    email = row_value(row, columns, "email").casefold()
    frequency = row_value(row, columns, "frequency")
    amount = row_value(row, columns, "amount")
    pledge_date = row_value(row, columns, "pledge_date")
    note = ""

    if not name:
        raise QboDonorImportError(f"Row {row_number}: donor name is required.")

    # If there is no email found for this donor generate one based on the name
    if not email:
        generated_name = ".".join(
            name.replace(",", "").replace(".", " ").split()
        ).lower()
        email = f"{generated_name}@fake.email.replace.with.real.one"
        note = f"Note: Email address was generated based on name. It should be replaced with a real email address."

    try:
        Donor(name=name, email=email, phone=phone).full_clean()
    except ValidationError as error:
        details = "; ".join(
            f'{field}: {", ".join(field_messages)}'
            for field, field_messages in error.message_dict.items()
        )
        raise QboDonorImportError(
            f"Row {row_number}: invalid donor details ({details}) {name} {email} {phone}."
        ) from None

    return {
        "name": name,
        "company_name": company_name,
        "street_address": street_address,
        "city": city,
        "state": state,
        "zip_code": zip_code,
        "country": country,
        "phone": _parse_phone(phone, row_number),
        "email": email,
        "frequency": frequency,
        "amount": _parse_amount(amount, row_number),
        "pledge_date": _parse_date(pledge_date, row_number),
        "note": note,
    }


@transaction.atomic
def import_qbo_donor_csv(content):
    """Import completed QBO donor rows; any invalid eligible row rolls back the file."""
    if isinstance(content, bytes):
        try:
            content = content.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise QboDonorImportError("CSV must be encoded as UTF-8.") from None

    reader = csv.DictReader(io.StringIO(content.lstrip("\ufeff")))
    if not reader.fieldnames:
        raise QboDonorImportError("CSV is empty or has no header row.")
    columns = column_map(
        reader.fieldnames, field_alias=FIELD_ALIASES, required_fields=REQUIRED_FIELDS
    )

    new_donor_count = 0
    update_count = 0
    for row_number, row in enumerate(reader, start=1):
        values = _validated_donor(row, columns, row_number)
        donation_entry = QboDonorEntry(**values)
        donor, created = Donor.objects.get_or_create(
            email__iexact=donation_entry.email,
            defaults={
                "name": donation_entry.name,
                "email": donation_entry.email,
                "phone": donation_entry.phone,
            },
        )
        if created:
            new_donor_count += 1

        updated_fields = []
        # Go through fields and see if they need to be updated
        for field in UPDATABLE_FIELDS:
            existing_val = getattr(donor, field)
            entry_val = getattr(donation_entry, field)
            if entry_val and existing_val != entry_val:
                setattr(donor, field, entry_val)
                updated_fields.append(field)

        if updated_fields:
            donor.save(update_fields=updated_fields)
            update_count += 1

    return QboDonorImportResult(imported=new_donor_count, updated=update_count)
