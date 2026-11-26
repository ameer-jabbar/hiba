from dataclasses import dataclass
from datetime import date
from decimal import Decimal


@dataclass(frozen=True)
class DonationEntry:
    transaction_id: str
    email: str
    name: str
    phone: str
    date: date
    amount: Decimal
    currency: str
    transaction_type: str
    subscription_id: str
    is_recurring: bool
    donation_type: str
