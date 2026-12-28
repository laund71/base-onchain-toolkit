"""EIP-55 mixed-case checksum addresses.

Reference: https://eips.ethereum.org/EIPS/eip-55
"""

from __future__ import annotations

from base_toolkit.abi import normalize_address
from base_toolkit.keccak import keccak256


def to_checksum_address(address: str) -> str:
    """Return the EIP-55 checksummed form of an address."""
    lowered = normalize_address(address)
    body = lowered[2:]
    digest = keccak256(body.encode("ascii")).hex()
    chars = []
    for index, char in enumerate(body):
        if char.isdigit():
            chars.append(char)
        elif int(digest[index], 16) >= 8:
            chars.append(char.upper())
        else:
            chars.append(char.lower())
    return "0x" + "".join(chars)


def is_checksum_address(address: str) -> bool:
    """Return True when address is valid hex and matches its EIP-55 checksum.

    All-lowercase and all-uppercase addresses are accepted only when that form
    is exactly the checksum, which is rare. Mixed-case addresses must match.
    """
    try:
        expected = to_checksum_address(address)
    except ValueError:
        return False
    value = address.strip()
    if not value.startswith("0x"):
        return False
    return value == expected


def checksum_matches_or_unchecksummed(address: str) -> bool:
    """Accept a lowercase, uppercase, or correctly checksummed address.

    Reject mixed-case addresses whose capitalization does not match EIP-55.
    """
    try:
        expected = to_checksum_address(address)
    except ValueError:
        return False
    value = address.strip()
    body = value[2:] if value.startswith(("0x", "0X")) else ""
    if body.lower() == body or body.upper() == body:
        return True
    return value.startswith("0x") and value == expected
