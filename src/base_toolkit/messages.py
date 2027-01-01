"""Offline EIP-191 personal signed message hashing.

Reference: https://eips.ethereum.org/EIPS/eip-191

These helpers only build and hash the personal-sign payload. They do not
sign, recover, or submit anything.
"""

from __future__ import annotations

from base_toolkit.keccak import keccak256

PERSONAL_SIGN_PREFIX = b"\x19Ethereum Signed Message:\n"


def _message_bytes(message: str | bytes) -> bytes:
    if isinstance(message, str):
        return message.encode("utf-8")
    if isinstance(message, (bytes, bytearray)):
        return bytes(message)
    raise TypeError("message must be str or bytes")


def personal_message_bytes(message: str | bytes) -> bytes:
    """Return the EIP-191 personal-sign payload for message.

    The length prefix is the decimal byte length, not the character count.
    """
    raw = _message_bytes(message)
    return PERSONAL_SIGN_PREFIX + str(len(raw)).encode("ascii") + raw


def hash_personal_message(message: str | bytes) -> bytes:
    """Return keccak256 of the EIP-191 personal-sign payload."""
    return keccak256(personal_message_bytes(message))


def hash_personal_message_hex(message: str | bytes) -> str:
    """Return the personal-sign digest as 0x-prefixed hex."""
    return "0x" + hash_personal_message(message).hex()
