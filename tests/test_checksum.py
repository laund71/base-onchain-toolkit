import pytest

from base_toolkit.checksum import (
    checksum_matches_or_unchecksummed,
    is_checksum_address,
    to_checksum_address,
)
from base_toolkit.keccak import keccak256_hex

# EIP-55 specification examples.
EIP55_VECTORS = (
    "0x5aAeb6053F3E94C9b9A09f33669435E7Ef1BeAed",
    "0xfB6916095ca1df60bB79Ce92cE3Ea74c37c5d359",
    "0xdbF03B407c01E7cD3CBea99509d93f8DDDC8C6FB",
    "0xD1220A0cf47c7B9Be7A2E6BA89F429762e7b9aDb",
)


def test_keccak256_known_vectors():
    assert keccak256_hex(b"") == "0xc5d2460186f7233c927e7db2dcc703c0e500b653ca82273b7bfad8045d85a470"
    assert keccak256_hex(b"abc") == "0x4e03657aea45a94fc7d47ba826c8d667c0d1e6e33a64a036ec44f58fa12d6c45"


def test_keccak256_rejects_text():
    with pytest.raises(ValueError):
        keccak256_hex("abc")  # type: ignore[arg-type]


@pytest.mark.parametrize("expected", EIP55_VECTORS)
def test_eip55_vectors(expected):
    assert to_checksum_address(expected.lower()) == expected
    assert to_checksum_address(expected) == expected
    assert is_checksum_address(expected)


def test_checksum_rejects_wrong_mixed_case():
    bad = "0x5aaeb6053F3E94C9b9A09f33669435E7Ef1BeAed"
    assert not is_checksum_address(bad)
    assert not checksum_matches_or_unchecksummed(bad)
    assert checksum_matches_or_unchecksummed(bad.lower())
    assert checksum_matches_or_unchecksummed("0x" + bad[2:].upper())


def test_checksum_rejects_invalid_addresses():
    assert not is_checksum_address("0x1234")
    assert not is_checksum_address("not-an-address")
    with pytest.raises(ValueError):
        to_checksum_address("0x1234")


def test_base_usdc_checksum_is_stable():
    usdc = "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913"
    assert to_checksum_address(usdc.lower()) == usdc
