from decimal import Decimal, localcontext

import pytest

from base_toolkit.units import (
    ETH_DECIMALS,
    USDC_DECIMALS,
    format_decimal,
    format_units,
    from_base_units,
    to_base_units,
)


def test_usdc_conversion_and_format() -> None:
    assert to_base_units("12.345678", USDC_DECIMALS) == 12_345_678
    assert from_base_units(12_345_678, 6) == Decimal("12.345678")
    assert format_units(12_500_000, 6, "USDC") == "12.500000 USDC"
    assert format_units(12_500_000, 6, "USDC", strip_zeros=True) == "12.5 USDC"


def test_eth_conversion_ignores_decimal_context() -> None:
    wei = 123456789012345678901234567890123456789
    with localcontext() as context:
        context.prec = 5
        value = from_base_units(wei, ETH_DECIMALS)
        assert to_base_units(value, ETH_DECIMALS) == wei
        assert format_units(1, 18) == "0.000000000000000001"
    assert to_base_units(Decimal("1.5"), 18) == 1_500_000_000_000_000_000
    assert to_base_units(3, 18) == 3 * 10**18


def test_zero_decimals_and_zero_amounts() -> None:
    assert to_base_units("42", 0) == 42
    assert to_base_units("42.000", 0) == 42
    assert from_base_units(42, 0) == Decimal(42)
    assert format_units(42, 0) == "42"
    assert to_base_units(0, 77) == 0
    assert format_units(0, 6) == "0.000000"
    assert format_units(0, 6, strip_zeros=True) == "0"
    assert format_decimal(Decimal("-0.00")) == "0"


def test_high_decimals_round_trip() -> None:
    for decimals in range(78):
        for amount in (0, 1, 10**decimals, 2**256 - 1):
            assert to_base_units(from_base_units(amount, decimals), decimals) == amount
            assert to_base_units(format_units(amount, decimals), decimals) == amount


def test_formatting_avoids_exponents() -> None:
    assert format_decimal(Decimal("1E+12")) == "1000000000000"
    assert format_decimal(Decimal("1E-8")) == "0.00000001"
    assert format_decimal(Decimal("1234567.8900"), group=True) == "1,234,567.89"
    assert format_units(1_234_500_000, 6, group=True) == "1,234.500000"
    assert to_base_units("1.2e-4", 6) == 120


@pytest.mark.parametrize(
    "amount",
    [-1, "-0.1", Decimal("-1"), True, False, 1.5, "", "abc", "NaN", "Infinity",
     Decimal("NaN"), Decimal("sNaN"), Decimal("Infinity"), "1_000", None],
)
def test_invalid_token_amounts(amount: object) -> None:
    with pytest.raises(ValueError):
        to_base_units(amount, 6)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        format_decimal(amount)  # type: ignore[arg-type]


@pytest.mark.parametrize("amount", [-1, True, False, 1.0, "1", Decimal(1)])
def test_invalid_base_units(amount: object) -> None:
    with pytest.raises(ValueError):
        from_base_units(amount, 6)  # type: ignore[arg-type]


@pytest.mark.parametrize("decimals", [-1, 78, True, 1.5, "6"])
def test_invalid_decimals(decimals: object) -> None:
    with pytest.raises(ValueError):
        from_base_units(1, decimals)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        to_base_units("1", decimals)  # type: ignore[arg-type]


@pytest.mark.parametrize(("amount", "decimals"), [("0.0000001", 6), ("1.5", 0), ("1E-100", 77)])
def test_excess_precision_is_rejected(amount: str, decimals: int) -> None:
    with pytest.raises(ValueError, match="decimal places"):
        to_base_units(amount, decimals)


def test_extreme_exponents_are_rejected() -> None:
    with pytest.raises(ValueError):
        to_base_units("1E+999999", 18)
    with pytest.raises(ValueError):
        to_base_units("1E-999999", 18)
