from datetime import datetime
from decimal import Decimal

import pytest
from sqlalchemy import text

from app.database import engine
from app.fees import (
    FeeCalculator,
    FixedFeeStrategy,
    PercentageFeeStrategy,
    TieredFeeStrategy,
    calculate_commission,
    calculate_paylink_income,
)


def test_electricity_fixed_fee():
    calculator = FeeCalculator(FixedFeeStrategy())
    assert calculator.calculate(100) == Decimal("2.50")


def test_water_fixed_fee():
    calculator = FeeCalculator(FixedFeeStrategy())
    assert calculator.calculate(500) == Decimal("2.50")


def test_mobile_percentage_fee():
    calculator = FeeCalculator(PercentageFeeStrategy())
    assert calculator.calculate(200) == Decimal("3.00")


def test_mobile_minimum_fee():
    calculator = FeeCalculator(PercentageFeeStrategy())
    assert calculator.calculate(20) == Decimal("1.00")


def test_internet_fee_at_200():
    calculator = FeeCalculator(TieredFeeStrategy())
    assert calculator.calculate(200) == Decimal("2.00")


def test_internet_fee_above_200():
    calculator = FeeCalculator(TieredFeeStrategy())
    assert calculator.calculate(201) == Decimal("4.00")


def test_agent_commission():
    assert calculate_commission(Decimal("10.00")) == Decimal("4.00")


def test_paylink_income():
    assert calculate_paylink_income(
        Decimal("10.00"),
        Decimal("4.00")
    ) == Decimal("6.00")


def test_invalid_amount():
    calculator = FeeCalculator(FixedFeeStrategy())

    with pytest.raises(ValueError):
        calculator.calculate(-10)


def test_zero_amount():
    calculator = FeeCalculator(PercentageFeeStrategy())

    with pytest.raises(ValueError):
        calculator.calculate(0)


def test_invalid_commission_rate():
    with pytest.raises(ValueError):
        calculate_commission(10, Decimal("1.5"))


from app.fees import calculate_fee


def test_database_electricity_fee():
    assert calculate_fee("ELECTRICITY", 100) == Decimal("2.50")


def test_database_water_fee():
    assert calculate_fee("WATER", 100) == Decimal("2.50")


def test_database_mobile_fee():
    assert calculate_fee("MOBILE", 200) == Decimal("3.00")


def test_database_internet_fee():
    assert calculate_fee("INTERNET", 201) == Decimal("4.00")


def test_promotional_fee_is_applied():
    # Commit the temporary promotion before calculating the fee.
    with engine.begin() as connection:
        connection.execute(text("""
            UPDATE fee_rules
            SET promotional_fee = 0.00,
                starts_at = '2026-12-01',
                ends_at = '2027-01-01'
            WHERE name = 'ELECTRICITY'
        """))

    try:
        result = calculate_fee(
            "ELECTRICITY",
            100,
            now=datetime(2026, 12, 15)
        )
        assert result == Decimal("0.00")

    finally:
        with engine.begin() as connection:
            connection.execute(text("""
                UPDATE fee_rules
                SET promotional_fee = NULL,
                    starts_at = NULL,
                    ends_at = NULL
                WHERE name = 'ELECTRICITY'
            """))


def test_expired_promotion_does_not_apply():
    with engine.begin() as connection:
        connection.execute(text("""
            UPDATE fee_rules
            SET promotional_fee = 0.00,
                starts_at = '2026-11-01',
                ends_at = '2026-12-01'
            WHERE name = 'ELECTRICITY'
        """))

    try:
        result = calculate_fee(
            "ELECTRICITY",
            100,
            now=datetime(2026, 12, 15)
        )
        assert result == Decimal("2.50")

    finally:
        with engine.begin() as connection:
            connection.execute(text("""
                UPDATE fee_rules
                SET promotional_fee = NULL,
                    starts_at = NULL,
                    ends_at = NULL
                WHERE name = 'ELECTRICITY'
            """)
)
