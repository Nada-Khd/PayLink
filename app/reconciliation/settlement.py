import csv
from decimal import Decimal, InvalidOperation
from pathlib import Path

from app.reconciliation.models import SettlementRecord

REQUIRED_COLUMNS = {"reference", "amount", "status"}
VALID_STATUSES = {"SUCCESS", "FAILED"}


def _parse_amount(value: str) -> Decimal:
    try:
        amount = Decimal(value)
    except InvalidOperation as error:
        raise ValueError("Invalid settlement amount") from error

    if not amount.is_finite() or amount <= 0:
        raise ValueError("Invalid settlement amount")

    if amount.as_tuple().exponent < -2:
        raise ValueError("Amount must have at most two decimal places")

    return amount


def read_settlement_file(
    file_path: str | Path,
) -> list[SettlementRecord]:
    records = []
    seen_references = set()

    try:
        with open(file_path, encoding="utf-8-sig", newline="") as file:
            reader = csv.DictReader(file, strict=True)

            if (
                not reader.fieldnames
                or set(reader.fieldnames) != REQUIRED_COLUMNS
                or len(reader.fieldnames) != len(REQUIRED_COLUMNS)
            ):
                raise ValueError("Invalid settlement columns")

            for row in reader:
                if None in row or any(
                    value is None for value in row.values()
                ):
                    raise ValueError("Invalid settlement row")

                reference = row["reference"].strip()
                status = row["status"].strip()
                amount = _parse_amount(row["amount"].strip())

                if not reference:
                    raise ValueError("Missing payment reference")

                if reference in seen_references:
                    raise ValueError("Duplicate payment reference")

                if status not in VALID_STATUSES:
                    raise ValueError("Invalid settlement status")

                records.append(
                    SettlementRecord(
                        reference=reference,
                        amount=amount,
                        status=status,
                    )
                )

                seen_references.add(reference)

    except csv.Error as error:
        raise ValueError("Malformed settlement CSV") from error

    return records