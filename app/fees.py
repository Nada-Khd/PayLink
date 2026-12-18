
from abc import ABC, abstractmethod
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from sqlalchemy import text

from app.database import engine

CENT = Decimal("0.01")


def money(value):
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as error:
        raise ValueError("Amount must be a valid number.") from error

    if not amount.is_finite() or amount <= 0:
        raise ValueError("Amount must be greater than zero.")

    return amount


def round_fee(value):
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


# Strategy interface
class FeeStrategy(ABC):

    @abstractmethod
    def calculate(self, amount):
        pass


# Electricity and water: fixed 2.50 EGP
class FixedFeeStrategy(FeeStrategy):

    def __init__(self, fee=Decimal("2.50")):
        self.fee = Decimal(str(fee))

    def calculate(self, amount):
        money(amount)
        return round_fee(self.fee)


# Mobile top-up: 1.5%, minimum 1 EGP
class PercentageFeeStrategy(FeeStrategy):

    def __init__(
        self,
        rate=Decimal("0.015"),
        minimum=Decimal("1.00")
    ):
        self.rate = Decimal(str(rate))
        self.minimum = Decimal(str(minimum))

    def calculate(self, amount):
        amount = money(amount)
        calculated = amount * self.rate

        return round_fee(max(calculated, self.minimum))


# Internet: 2 EGP up to 200, otherwise 4 EGP
class TieredFeeStrategy(FeeStrategy):

    def __init__(
        self,
        limit=Decimal("200.00"),
        low_fee=Decimal("2.00"),
        high_fee=Decimal("4.00")
    ):
        self.limit = Decimal(str(limit))
        self.low_fee = Decimal(str(low_fee))
        self.high_fee = Decimal(str(high_fee))

    def calculate(self, amount):
        amount = money(amount)

        if amount <= self.limit:
            return round_fee(self.low_fee)

        return round_fee(self.high_fee)


# Fee calculator using Strategy Pattern
class FeeCalculator:

    def __init__(self, strategy):
        self.strategy = strategy

    def calculate(self, amount):
        return self.strategy.calculate(amount)


def calculate_commission(fee, commission_rate=Decimal("0.40")):
    fee = Decimal(str(fee))
    rate = Decimal(str(commission_rate))

    if not fee.is_finite() or fee < 0:
        raise ValueError("Fee cannot be negative.")

    if not rate.is_finite() or rate < 0 or rate > 1:
        raise ValueError("Commission rate must be between 0 and 1.")

    return round_fee(fee * rate)


def calculate_paylink_income(fee, commission):
    fee = Decimal(str(fee))
    commission = Decimal(str(commission))

    if not fee.is_finite() or not commission.is_finite():
        raise ValueError("Fee and commission must be finite.")

    if fee < 0 or commission < 0 or commission > fee:
        raise ValueError("Invalid fee or commission.")

    return round_fee(fee - commission)




def calculate_fee(service_name, amount, now=None):
    """
    Read a service's fee rule from SQL Server.
    Apply promotional fees only during their configured period.
    """
    amount = money(amount)
    service_name = service_name.strip().upper()
    current_time = now or datetime.now()

    with engine.connect() as connection:
        rule = connection.execute(text("""
            SELECT TOP 1 *
            FROM fee_rules
            WHERE UPPER(name) = :service_name
              AND is_active = 1
            ORDER BY id DESC
        """), {
            "service_name": service_name
        }).mappings().first()

    if rule is None:
        raise ValueError(
            f"No active fee rule found for {service_name}."
        )

    # Check whether a promotion is currently active.
    promotion_is_active = (
        rule["starts_at"] is not None
        and rule["ends_at"] is not None
        and rule["promotional_fee"] is not None
        and rule["starts_at"] <= current_time < rule["ends_at"]
    )

    if promotion_is_active:
        return round_fee(Decimal(str(rule["promotional_fee"])))

    # Calculate the normal fee when there is no active promotion.
    fee_type = rule["fee_type"]

    if fee_type == "FIXED":
        strategy = FixedFeeStrategy(rule["fixed_amount"])

    elif fee_type == "PERCENT":
        strategy = PercentageFeeStrategy(
            rate=rule["percent_rate"],
            minimum=rule["min_fee"] or Decimal("0.00")
        )

    elif fee_type == "TIERED":
        strategy = TieredFeeStrategy(
            limit=rule["tier_limit"],
            low_fee=rule["tier_low_fee"],
            high_fee=rule["tier_high_fee"]
        )

    else:
        raise ValueError(f"Unsupported fee type: {fee_type}")

    return FeeCalculator(strategy).calculate(amount)




def calculate_agent_commission(fee, agent_id):
    """
    Calculate commission using the agent's configured rate.
    """
    if not agent_id:
        return Decimal("0.00")

    with engine.connect() as connection:
        agent = connection.execute(text("""
            SELECT commission_rate
            FROM agents
            WHERE id = :agent_id
        """), {"agent_id": agent_id}).first()

    if agent is None:
        raise ValueError("Agent not found.")

    return calculate_commission(fee, agent[0])
