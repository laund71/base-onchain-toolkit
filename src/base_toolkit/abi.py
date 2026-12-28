"""Minimal ABI encoding and decoding for common ERC-20 reads.

Supported calls: balanceOf, allowance, decimals, symbol, and totalSupply.
No third-party ABI library is required.
"""

from __future__ import annotations

SELECTOR_BALANCE_OF = "70a08231"
SELECTOR_ALLOWANCE = "dd62ed3e"
SELECTOR_DECIMALS = "313ce567"
SELECTOR_SYMBOL = "95d89b41"
SELECTOR_TOTAL_SUPPLY = "18160ddd"


def normalize_address(address: str) -> str:
    """Return a lowercase 0x-prefixed 20-byte address, or raise ValueError."""
    if not isinstance(address, str):
        raise ValueError("address must be a string")
    value = address.strip()
    if not value.startswith(("0x", "0X")):
        raise ValueError(f"address must start with 0x: {address!r}")
    body = value[2:]
    if len(body) != 40:
        raise ValueError(f"address must be 20 bytes: {address!r}")
    try:
        int(body, 16)
    except ValueError as exc:
        raise ValueError(f"address is not hex: {address!r}") from exc
    return "0x" + body.lower()


def encode_address(address: str) -> str:
    """Left-pad an address to a 32-byte ABI word, without a 0x prefix."""
    return normalize_address(address)[2:].rjust(64, "0")


def encode_uint256(value: int) -> str:
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise ValueError("uint256 must be a non-negative integer")
    if value >= 2**256:
        raise ValueError("uint256 overflow")
    return format(value, "064x")


def encode_bytes(data: bytes) -> str:
    """ABI-encode a dynamic bytes value (offset is supplied by the caller context).

    Returns length word plus right-padded data, without a leading offset word.
    """
    if not isinstance(data, (bytes, bytearray)):
        raise ValueError("data must be bytes")
    raw = bytes(data)
    padded_len = (len(raw) + 31) // 32 * 32
    return encode_uint256(len(raw)) + raw.hex().ljust(padded_len * 2, "0")


def _call(selector: str, *words: str) -> str:
    return "0x" + selector + "".join(words)


def encode_balance_of(owner: str) -> str:
    return _call(SELECTOR_BALANCE_OF, encode_address(owner))


def encode_allowance(owner: str, spender: str) -> str:
    return _call(SELECTOR_ALLOWANCE, encode_address(owner), encode_address(spender))


def encode_decimals() -> str:
    return _call(SELECTOR_DECIMALS)


def encode_symbol() -> str:
    return _call(SELECTOR_SYMBOL)


def encode_total_supply() -> str:
    return _call(SELECTOR_TOTAL_SUPPLY)


def encode_bytes_call(selector: str, data: bytes) -> str:
    """Encode a call whose single argument is dynamic bytes."""
    if len(selector) != 8:
        raise ValueError("selector must be 4 bytes of hex")
    return "0x" + selector + encode_uint256(32) + encode_bytes(data)


def encode_uint_call(selector: str, value: int) -> str:
    if len(selector) != 8:
        raise ValueError("selector must be 4 bytes of hex")
    return "0x" + selector + encode_uint256(value)


def _payload(data: str) -> bytes:
    if not isinstance(data, str) or not data.startswith(("0x", "0X")):
        raise ValueError("ABI data must be 0x-prefixed hex")
    body = data[2:]
    if len(body) % 2:
        raise ValueError("ABI data has an odd number of hex digits")
    try:
        return bytes.fromhex(body)
    except ValueError as exc:
        raise ValueError("ABI data is not valid hex") from exc


def decode_uint256(data: str, word_index: int = 0) -> int:
    raw = _payload(data)
    start = word_index * 32
    end = start + 32
    if len(raw) < end:
        raise ValueError("ABI data is shorter than the requested uint256 word")
    return int.from_bytes(raw[start:end], "big")


def decode_string(data: str) -> str:
    """Decode an ABI string, or a bytes32 symbol used by older tokens."""
    raw = _payload(data)
    if len(raw) == 32:
        return raw.rstrip(b"\x00").decode("utf-8", errors="replace")
    if len(raw) < 64:
        raise ValueError("ABI string data is too short")
    offset = int.from_bytes(raw[0:32], "big")
    if offset + 32 > len(raw):
        raise ValueError("ABI string offset is out of range")
    length = int.from_bytes(raw[offset : offset + 32], "big")
    start = offset + 32
    end = start + length
    if end > len(raw):
        raise ValueError("ABI string length is out of range")
    return raw[start:end].decode("utf-8", errors="replace")
