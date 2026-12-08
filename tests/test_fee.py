"""Fee rules from the practical, checked in cents with Decimal."""

from decimal import Decimal

import pytest

from app.fee import calculate_fee, calculate_total


@pytest.mark.parametrize(
    ("amount", "expected_fee"),
    [
        pytest.param("10.00", "2.00", id="minimum-amount"),
        pytest.param("50.00", "2.00", id="percentage-below-minimum"),
        pytest.param("66.67", "2.00", id="percentage-rounds-to-minimum"),
        pytest.param("100.00", "3.00", id="percentage-above-minimum"),
        pytest.param("105.50", "3.17", id="round-half-up"),
        pytest.param("1000.00", "30.00", id="maximum-amount"),
    ],
)
def test_calculate_fee(amount: str, expected_fee: str) -> None:
    assert calculate_fee(Decimal(amount)) == Decimal(expected_fee)


@pytest.mark.parametrize(
    ("amount", "expected_fee", "expected_total"),
    [
        ("10.00", "2.00", "12.00"),
        ("100.00", "3.00", "103.00"),
        ("105.50", "3.17", "108.67"),
        ("1000.00", "30.00", "1030.00"),
    ],
)
def test_calculate_total_is_amount_plus_fee(
    amount: str,
    expected_fee: str,
    expected_total: str,
) -> None:
    fee, total = calculate_total(Decimal(amount))
    assert fee == Decimal(expected_fee)
    assert total == Decimal(expected_total)
    assert total == Decimal(amount) + fee


@pytest.mark.parametrize("amount", ["9.99", "1000.01", "0.00", "-5.00"])
def test_amount_outside_limits_is_rejected(amount: str) -> None:
    with pytest.raises(ValueError, match="between 10.00 and 1000.00"):
        calculate_fee(Decimal(amount))
    with pytest.raises(ValueError, match="between 10.00 and 1000.00"):
        calculate_total(Decimal(amount))


def test_non_finite_amount_is_rejected() -> None:
    with pytest.raises(ValueError, match="between 10.00 and 1000.00"):
        calculate_fee(Decimal("NaN"))


def test_float_is_rejected() -> None:
    with pytest.raises(TypeError, match="Decimal"):
        calculate_fee(105.50)
