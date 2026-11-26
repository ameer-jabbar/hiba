from dataclasses import dataclass


@dataclass(frozen=True)
class PayPalImportResult:
    imported: int
    duplicates: int
    ignored: int
