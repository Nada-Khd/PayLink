from decimal import Decimal

import pytest

from app.reconciliation.models import SettlementRecord
from app.reconciliation.settlement import read_settlement_file


def test_read_valid_settlement_file(tmp_path):
    file = tmp_path / "settlement.csv"

    file.write_text(
        "reference,amount,status\n"
        "PAY-001,350.00,SUCCESS\n"
        "PAY-002,200.00,FAILED\n",
        encoding="utf-8",
    )

    records = read_settlement_file(file)

    assert records == [
        SettlementRecord(
            reference="PAY-001",
            amount=Decimal("350.00"),
            status="SUCCESS",
        ),
        SettlementRecord(
            reference="PAY-002",
            amount=Decimal("200.00"),
            status="FAILED",
        ),
    ]


def test_read_empty_settlement_file(tmp_path):
    file = tmp_path / "settlement.csv"

    file.write_text(
        "reference,amount,status\n",
        encoding="utf-8",
    )

    assert read_settlement_file(file) == []


def test_missing_required_column(tmp_path):
    file = tmp_path / "settlement.csv"

    file.write_text(
        "reference,amount\n"
        "PAY-001,350.00\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError):
        read_settlement_file(file)


@pytest.mark.parametrize(
    "amount",
    ["abc", "-50", "0", "", "NaN", "Infinity", "10.123"],
)
def test_invalid_amount(tmp_path, amount):
    file = tmp_path / "settlement.csv"

    file.write_text(
        "reference,amount,status\n"
        f"PAY-001,{amount},SUCCESS\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError):
        read_settlement_file(file)


def test_missing_reference(tmp_path):
    file = tmp_path / "settlement.csv"

    file.write_text(
        "reference,amount,status\n"
        ",350.00,SUCCESS\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError):
        read_settlement_file(file)


def test_invalid_status(tmp_path):
    file = tmp_path / "settlement.csv"

    file.write_text(
        "reference,amount,status\n"
        "PAY-001,350.00,INVALID\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError):
        read_settlement_file(file)


def test_duplicate_reference(tmp_path):
    file = tmp_path / "settlement.csv"

    file.write_text(
        "reference,amount,status\n"
        "PAY-001,350.00,SUCCESS\n"
        "PAY-001,350.00,SUCCESS\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError):
        read_settlement_file(file)


def test_incomplete_row(tmp_path):
    file = tmp_path / "settlement.csv"

    file.write_text(
        "reference,amount,status\n"
        "PAY-001,350.00\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError):
        read_settlement_file(file)


def test_extra_row_value(tmp_path):
    file = tmp_path / "settlement.csv"

    file.write_text(
        "reference,amount,status\n"
        "PAY-001,350.00,SUCCESS,EXTRA\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError):
        read_settlement_file(file)


def test_file_not_found(tmp_path):
    file = tmp_path / "missing.csv"

    with pytest.raises(FileNotFoundError):
        read_settlement_file(file)

def test_completely_empty_file(tmp_path):
    file = tmp_path / "settlement.csv"

    file.write_text("", encoding="utf-8")

    with pytest.raises(ValueError):
        read_settlement_file(file)


def test_duplicate_columns(tmp_path):
    file = tmp_path / "settlement.csv"

    file.write_text(
        "reference,amount,status,status\n"
        "PAY-001,350.00,SUCCESS,SUCCESS\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError):
        read_settlement_file(file)


def test_extra_column(tmp_path):
    file = tmp_path / "settlement.csv"

    file.write_text(
        "reference,amount,status,extra\n"
        "PAY-001,350.00,SUCCESS,EXTRA\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError):
        read_settlement_file(file)


def test_malformed_csv(tmp_path):
    file = tmp_path / "settlement.csv"

    file.write_text(
        "reference,amount,status\n"
        'PAY-001,350.00,"SUCCESS\n',
        encoding="utf-8",
    )

    with pytest.raises(ValueError):
        read_settlement_file(file)


def test_utf8_bom_file(tmp_path):
    file = tmp_path / "settlement.csv"

    file.write_text(
        "reference,amount,status\n"
        "PAY-001,350.00,SUCCESS\n",
        encoding="utf-8-sig",
    )

    assert read_settlement_file(file) == [
        SettlementRecord(
            "PAY-001",
            Decimal("350.00"),
            "SUCCESS",
        )
    ]