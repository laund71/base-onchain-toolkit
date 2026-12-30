"""Exact conversions between integer token base units and decimal amounts.

Conversions use Decimal and never round. Supported token decimals range from
0 through 77, covering ordinary ERC-20 tokens as well as USDC and ETH.
"""

from __future__ import annotations

import re
from decimal import Decimal

USDC_DECIMALS = 6
ETH_DECIMALS = 18
MAX_DECIMALS = 77

Amount = str | int | Decimal

_AMOUNT = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")
_MAX_EXPONENT = 10_000


def _decimals(decimals: int) -> int:
    if not isinstance(decimals, int) or isinstance(decimals, bool) or not 0 <= decimals <= MAX_DECIMALS:
        raise ValueError(f"decimals must be an integer between 0 and {MAX_DECIMALS}")
    return decimals


def _base(amount: int) -> int:
    if not isinstance(amount, int) or isinstance(amount, bool) or amount < 0:
        raise ValueError("base units must be a non-negative integer")
    return amount


def _amount(value: Amount) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, (str, int, Decimal)):
        raise ValueError("amount must be a decimal string, integer, or Decimal")
    if isinstance(value, str):
        if len(value) > _MAX_EXPONENT or _AMOUNT.fullmatch(value) is None:
            raise ValueError(f"invalid amount {value!r}")
        try:
            amount = Decimal(value)
        except ArithmeticError as exc:
            raise ValueError(f"invalid amount {value!r}") from exc
    else:
        amount = Decimal(value) if isinstance(value, int) else value
    if not amount.is_finite():
        raise ValueError("amount must be finite")
    if amount < 0:
        raise ValueError("amount must be non-negative")
    return amount


def from_base_units(amount: int, decimals: int) -> Decimal:
    """Convert integer base units to an exact decimal token amount."""
    _base(amount)
    _decimals(decimals)
    digits = tuple(int(char) for char in str(amount))
    return Decimal((0, digits, -decimals))


def to_base_units(amount: Amount, decimals: int) -> int:
    """Convert a decimal token amount to integer base units without rounding.

    Raises ValueError if the amount cannot be represented exactly at the given
    number of decimals. Insignificant trailing zeros are allowed.
    """
    _decimals(decimals)
    value = _amount(amount)
    if value.is_zero():
        return 0
    _, digit_tuple, exponent = value.as_tuple()
    assert isinstance(exponent, int)
    if len(digit_tuple) > _MAX_EXPONENT or abs(exponent) > _MAX_EXPONENT + 100:
        raise ValueError("amount exponent or precision is too large")
    coefficient = int("".join(str(digit) for digit in digit_tuple))
    shift = exponent + decimals
    if shift >= 0:
        if shift > _MAX_EXPONENT:
            raise ValueError("amount exponent or precision is too large")
        return coefficient * 10**shift
    divisor = 10 ** (-shift)
    quotient, remainder = divmod(coefficient, divisor)
    if remainder:
        raise ValueError(f"amount has more than {decimals} decimal places")
    return quotient


def format_decimal(value: Amount, *, strip_zeros: bool = True, group: bool = False) -> str:
    """Render a non-negative decimal amount without scientific notation."""
    amount = _amount(value)
    if not amount.is_zero():
        _, digits, exponent = amount.as_tuple()
        assert isinstance(exponent, int)
        if len(digits) > _MAX_EXPONENT or abs(exponent) > _MAX_EXPONENT + 100:
            raise ValueError("amount exponent or precision is too large")
    elif abs(int(amount.as_tuple().exponent)) > _MAX_EXPONENT:
        amount = Decimal(0)
    text = format(amount, ",f" if group else "f")
    if text.startswith("-"):
        text = text[1:]
    if strip_zeros:
        if "." in text:
            text = text.rstrip("0").rstrip(".")
    return text


def format_units(
    amount: int,
    decimals: int,
    symbol: str | None = None,
    *,
    strip_zeros: bool = False,
    group: bool = False,
) -> str:
    """Format integer base units as a plain decimal string with an optional symbol."""
    if symbol is not None and not isinstance(symbol, str):
        raise ValueError("symbol must be a string")
    text = format_decimal(from_base_units(amount, decimals), strip_zeros=strip_zeros, group=group)
    return f"{text} {symbol}" if symbol else text
