import pytest

from base_toolkit.abi import (
    decode_string,
    decode_uint256,
    encode_allowance,
    encode_balance_of,
    encode_bytes_call,
    encode_decimals,
    encode_symbol,
    encode_total_supply,
    encode_uint_call,
    normalize_address,
)

OWNER = "0x5810557e386229a169c330e99a032952f468dc49"
SPENDER = "0x4200000000000000000000000000000000000010"


def test_normalize_address():
    assert normalize_address(OWNER.upper().replace("0X", "0x")) == OWNER
    with pytest.raises(ValueError):
        normalize_address("0x1234")
    with pytest.raises(ValueError):
        normalize_address("5810557e386229a169c330e99a032952f468dc49")


def test_encode_balance_of():
    encoded = encode_balance_of(OWNER)
    assert encoded == "0x70a08231" + OWNER[2:].rjust(64, "0")


def test_encode_allowance():
    encoded = encode_allowance(OWNER, SPENDER)
    assert encoded.startswith("0xdd62ed3e")
    assert encoded[10:74] == OWNER[2:].rjust(64, "0")
    assert encoded[74:] == SPENDER[2:].rjust(64, "0")


def test_encode_no_arg_calls():
    assert encode_decimals() == "0x313ce567"
    assert encode_symbol() == "0x95d89b41"
    assert encode_total_supply() == "0x18160ddd"


def test_decode_uint256():
    assert decode_uint256("0x" + format(6, "064x")) == 6
    assert decode_uint256("0x" + format(10**18, "064x")) == 10**18
    with pytest.raises(ValueError):
        decode_uint256("0x1234")


def test_decode_dynamic_string_symbol():
    # "USDC" returned by native USDC on Base
    data = (
        "0x"
        + format(32, "064x")
        + format(4, "064x")
        + b"USDC".hex().ljust(64, "0")
    )
    assert decode_string(data) == "USDC"


def test_decode_bytes32_symbol():
    data = "0x" + b"WETH".hex().ljust(64, "0")
    assert decode_string(data) == "WETH"


def test_encode_dynamic_bytes_and_uint_calls():
    encoded = encode_bytes_call("49948e0e", b"\x01\x02")
    assert encoded.startswith("0x49948e0e")
    assert encoded[10:74] == format(32, "064x")
    assert encoded[74:138] == format(2, "064x")
    assert encoded[138:142] == "0102"
    assert encode_uint_call("f1c7a58b", 200) == "0xf1c7a58b" + format(200, "064x")
