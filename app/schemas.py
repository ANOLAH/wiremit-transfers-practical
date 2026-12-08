"""JSON shapes for requests and responses.

Wire names are camelCase (``customerId``) because that is the request
body in the brief. Python attributes stay snake_case. Money is a string
with two decimal places so a fee of 2.00 cannot become the float 2.0.
"""

from datetime import datetime
from decimal import Decimal, InvalidOperation

from pydantic import BaseModel, ConfigDict, Field, field_serializer, field_validator
from pydantic.alias_generators import to_camel

from app.fee import CENTS

_API_CONFIG = ConfigDict(
    from_attributes=True,
    populate_by_name=True,
    alias_generator=to_camel,
)


def parse_amount(value: object) -> Decimal:
    """Turn a JSON number or a decimal string into cents.

    A JSON number arrives as a Python float. ``str(50.0)`` is ``"50.0"``,
    and ``Decimal`` then keeps the value exact. ``fee.py`` still refuses
    a bare float, so the conversion happens here, before any fee math.
    """
    if isinstance(value, bool) or not isinstance(value, (str, int, float, Decimal)):
        raise ValueError("amount must be a number or a decimal string")

    try:
        if isinstance(value, float):
            amount = Decimal(str(value))
        elif isinstance(value, str):
            amount = Decimal(value.strip())
        else:
            amount = Decimal(value)
    except InvalidOperation as exc:
        raise ValueError("amount must be a number or a decimal string") from exc

    if not amount.is_finite():
        raise ValueError("amount must be a finite number")

    cents = amount.quantize(CENTS)
    if amount != cents:
        raise ValueError("amount must have at most 2 decimal places")
    return cents


class TransferCreate(BaseModel):
    model_config = ConfigDict(
        populate_by_name=True,
        alias_generator=to_camel,
        json_schema_extra={
            "examples": [
                {"customerId": 1, "recipientId": 1, "amount": "50.00"}
            ]
        },
    )

    customer_id: int = Field(gt=0)
    recipient_id: int = Field(gt=0)
    amount: Decimal

    @field_validator("amount", mode="before")
    @classmethod
    def _amount(cls, value: object) -> Decimal:
        return parse_amount(value)


class TransferOut(BaseModel):
    model_config = _API_CONFIG

    id: int
    customer_id: int
    recipient_id: int
    amount: Decimal
    fee: Decimal
    total: Decimal
    status: str
    created_at: datetime

    @field_serializer("amount", "fee", "total")
    def _money(self, value: Decimal) -> str:
        return format(value.quantize(CENTS), "f")


class CustomerOut(BaseModel):
    model_config = _API_CONFIG

    id: int
    full_name: str
    email: str
    phone: str
    created_at: datetime


class RecipientOut(BaseModel):
    model_config = _API_CONFIG

    id: int
    customer_id: int
    full_name: str
    account_number: str
    bank_or_wallet: str
    created_at: datetime
