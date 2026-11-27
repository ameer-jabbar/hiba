from dataclasses import dataclass
from datetime import date
from decimal import Decimal


@dataclass(frozen=True)
class QboDonorImportResult:
    imported: int
    updated: int


@dataclass(frozen=True)
class QboDonorEntry:
    name: str
    company_name: str
    street_address: str
    city: str
    state: str
    country: str
    zip_code: str
    phone: str
    email: str
    frequency: str
    amount: Decimal
    pledge_date: date
    note: str
