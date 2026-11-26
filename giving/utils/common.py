from giving.exceptions.paypal import PayPalImportError


def column_map(headers, field_alias: dict, required_fields: tuple):
    normalized_headers = {
        header.strip().casefold(): header for header in headers if header
    }
    columns = {}
    for field, aliases in field_alias.items():
        for alias in aliases:
            if alias in normalized_headers:
                columns[field] = normalized_headers[alias]
                break

    missing = [field for field in required_fields if field not in columns]
    if missing:
        raise PayPalImportError(
            "CSV is missing required PayPal columns: " + ", ".join(missing) + "."
        )
    return columns


def row_value(row, columns, field) -> str:
    column = columns.get(field)
    return (row.get(column) or "").strip() if column else ""
