"""Canonical Recursive Length Prefix (RLP) encoding and decoding."""

from __future__ import annotations

from typing import Sequence, Union

RLPItem = Union[bytes, list["RLPItem"]]
RLPInput = Union[bytes, int, Sequence["RLPInput"]]


def int_bytes(value: int) -> bytes:
    """Encode a non-negative RLP integer; zero is the empty byte string."""
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise ValueError("RLP integer must be a non-negative integer")
    return value.to_bytes((value.bit_length() + 7) // 8, "big")


def bytes_int(value: RLPItem, max_bytes: int = 32) -> int:
    """Decode a canonical big-endian RLP integer."""
    if not isinstance(value, bytes):
        raise ValueError("RLP integer must be a byte string")
    if len(value) > max_bytes:
        raise ValueError("RLP integer is too large")
    if value.startswith(b"\x00"):
        raise ValueError("RLP integer has a leading zero")
    return int.from_bytes(value, "big")


def _header(length: int, short: int) -> bytes:
    if length <= 55:
        return bytes([short + length])
    size = int_bytes(length)
    return bytes([short + 55 + len(size)]) + size


def encode_rlp(value: RLPInput) -> bytes:
    """Encode bytes, non-negative integers, and nested lists or tuples."""
    return _encode(value, 0)


def _encode(value: RLPInput, depth: int) -> bytes:
    if depth > 64:
        raise ValueError("RLP nesting is too deep")
    if isinstance(value, bool):
        raise ValueError("booleans are not RLP values")
    if isinstance(value, int):
        value = int_bytes(value)
    if isinstance(value, bytes):
        if len(value) == 1 and value[0] < 0x80:
            return value
        return _header(len(value), 0x80) + value
    if isinstance(value, (list, tuple)):
        payload = b"".join(_encode(item, depth + 1) for item in value)
        return _header(len(payload), 0xC0) + payload
    raise ValueError("RLP values must be bytes, integers, or lists")


def decode_rlp(data: bytes) -> RLPItem:
    """Decode exactly one canonical RLP item and reject trailing bytes."""
    if not isinstance(data, bytes):
        raise ValueError("RLP input must be bytes")
    value, end = _decode(data, 0, len(data), 0)
    if end != len(data):
        raise ValueError("trailing bytes after RLP item")
    return value


def _decode(data: bytes, start: int, end: int, depth: int) -> tuple[RLPItem, int]:
    if depth > 64:
        raise ValueError("RLP nesting is too deep")
    if start >= end:
        raise ValueError("unexpected end of RLP data")
    prefix = data[start]
    if prefix < 0x80:
        return data[start : start + 1], start + 1

    is_list = prefix >= 0xC0
    short = 0xC0 if is_list else 0x80
    cursor = start + 1
    if prefix - short <= 55:
        length = prefix - short
    else:
        length_size = prefix - short - 55
        if cursor + length_size > end:
            raise ValueError("truncated RLP length")
        encoded_length = data[cursor : cursor + length_size]
        if encoded_length[0] == 0:
            raise ValueError("RLP length has a leading zero")
        length = int.from_bytes(encoded_length, "big")
        if length <= 55:
            raise ValueError("non-canonical RLP long form")
        cursor += length_size

    stop = cursor + length
    if stop > end:
        raise ValueError("truncated RLP payload")
    if not is_list:
        payload = data[cursor:stop]
        if length == 1 and payload[0] < 0x80:
            raise ValueError("non-canonical RLP single byte")
        return payload, stop

    items: list[RLPItem] = []
    while cursor < stop:
        item, cursor = _decode(data, cursor, stop, depth + 1)
        items.append(item)
    return items, stop
