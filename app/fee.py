"""Fee rules for a Wiremit transfer.

The fee is 3% of the send amount, rounded half up to the nearest cent,
with a minimum of USD 2.00. The customer pays amount + fee.

Amounts are decimal.Decimal values built from strings, such as
Decimal("105.50"). A Python float is already a binary approximation,
so it is rejected before any fee math runs.
"""

from decimal import Decimal, ROUND_HALF_UP

# Strings, not floats: Decimal("0.03") is exactly 3 percent.
FEE_RATE = Decimal("0.03")
MINIMUM_FEE = Decimal("2.00")
MINIMUM_AMOUNT = Decimal("10.00")
MAXIMUM_AMOUNT = Decimal("1000.00")
CENTS = Decimal("0.01")


def calculate_fee(amount: Decimal) -> Decimal:
    """Return the fee for ``amount``.

    The percentage is rounded to cents first. The USD 2.00 minimum is
    then applied to that already-rounded fee.
    """
    _check_amount(amount)
    percentage_fee = (amount * FEE_RATE).quantize(CENTS, rounding=ROUND_HALF_UP)
    return max(percentage_fee, MINIMUM_FEE)


def calculate_total(amount: Decimal) -> tuple[Decimal, Decimal]:
    """Return ``(fee, total)`` where ``total`` is amount + fee."""
    fee = calculate_fee(amount)
    return fee, amount + fee


def _check_amount(amount: Decimal) -> None:
    if not isinstance(amount, Decimal):
        raise TypeError(
            "amount must be a Decimal, for example Decimal('105.50')"
        )
    # NaN comparisons are never true, so NaN would skip the range check.
    if not amount.is_finite() or amount < MINIMUM_AMOUNT or amount > MAXIMUM_AMOUNT:
        raise ValueError(
            "amount must be between 10.00 and 1000.00 USD inclusive"
        )
