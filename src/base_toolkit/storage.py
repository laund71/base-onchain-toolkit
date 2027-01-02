"""Solidity storage location derivation and read-only storage value decoding.

Storage offsets are counted in bytes from the least significant byte of a word,
following Solidity's lower-order aligned layout. Slot arithmetic wraps modulo
2**256, as it does in the EVM.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Sequence

from base_toolkit import codec
from base_toolkit.blocks import normalize_block_tag
from base_toolkit.checksum import to_checksum_address
from base_toolkit.contracts import get_storage
from base_toolkit.keccak import keccak256
from base_toolkit.rpc import RpcClient, RpcError

MODULUS = 2**256
_VALUE_KINDS = {"uint", "int", "fixedbytes", "address", "bool"}


@dataclass(frozen=True)
class StorageLocation:
    slot: str
    offset: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _word(slot: int | str) -> int:
    if isinstance(slot, int) and not isinstance(slot, bool):
        if not 0 <= slot < MODULUS:
            raise ValueError("storage slot must be between 0 and 2**256 - 1")
        return slot
    if isinstance(slot, str):
        raw = codec.hex_to_bytes(slot)
        if len(raw) != 32:
            raise ValueError("hex storage slot must be 32 bytes")
        return int.from_bytes(raw, "big")
    raise ValueError("storage slot must be an integer or a 32-byte hex string")


def _bytes(value: int) -> bytes:
    return (value % MODULUS).to_bytes(32, "big")


def _hex(value: int) -> str:
    return "0x" + _bytes(value).hex()


def _index(value: int, label: str = "index") -> int:
    if not isinstance(value, int) or isinstance(value, bool) or not 0 <= value < MODULUS:
        raise ValueError(f"{label} must be a non-negative uint256 integer")
    return value


def _width(kind: Any) -> int:
    if kind.kind in {"uint", "int"}:
        return kind.size // 8
    if kind.kind == "fixedbytes":
        return kind.size
    if kind.kind == "address":
        return 20
    if kind.kind == "bool":
        return 1
    raise ValueError(f"{kind.canonical} is not a storage value type")


def _assign(types: Sequence[Any], start: int) -> tuple[list[StorageLocation], int]:
    slot = start
    offset = 0
    locations = []
    consumed = 0

    def move(count: int) -> None:
        nonlocal slot, consumed
        slot = (slot + count) % MODULUS
        consumed += count

    for kind in types:
        if kind.kind in _VALUE_KINDS:
            width = _width(kind)
            if offset + width > 32:
                move(1)
                offset = 0
            locations.append(StorageLocation(_hex(slot), offset))
            offset += width
            if offset == 32:
                move(1)
                offset = 0
        else:
            if offset:
                move(1)
                offset = 0
            locations.append(StorageLocation(_hex(slot), 0))
            move(_slots(kind))
    if offset:
        move(1)
    return locations, consumed


def _slots(kind: Any) -> int:
    if kind.kind in _VALUE_KINDS or kind.kind in {"bytes", "string", "array"}:
        return 1
    if kind.kind == "tuple":
        return _assign(kind.elements, 0)[1]
    if kind.kind == "fixed":
        element = kind.elements[0]
        if element.kind in _VALUE_KINDS:
            per_word = 32 // _width(element)
            return (kind.size + per_word - 1) // per_word
        return kind.size * _slots(element)
    raise ValueError(f"unsupported storage type {kind.canonical}")


def storage_layout(types: Sequence[str], start: int | str = 0) -> list[StorageLocation]:
    """Calculate locations for consecutively declared Solidity storage fields."""
    if isinstance(types, (str, bytes)) or not isinstance(types, (list, tuple)):
        raise ValueError("types must be a list of Solidity types")
    return _assign([codec._type(kind) for kind in types], _word(start))[0]


def mapping_slot(slot: int | str, key_type: str, key: Any) -> str:
    """Derive a mapping entry. String and bytes keys are concatenated unpadded."""
    base = _word(slot)
    kind = codec._type(key_type)
    if kind.kind == "string":
        if not isinstance(key, str):
            raise ValueError("string mapping key must be a string")
        encoded = key.encode("utf-8")
    elif kind.kind == "bytes":
        if not isinstance(key, (bytes, bytearray)):
            raise ValueError("bytes mapping key must be bytes")
        encoded = bytes(key)
    elif kind.kind in _VALUE_KINDS:
        encoded = codec.encode([key_type], [key])
    else:
        raise ValueError("unsupported Solidity mapping key type")
    return "0x" + keccak256(encoded + _bytes(base)).hex()


def array_element_location(
    slot: int | str,
    element_type: str,
    index: int,
    fixed_size: int | None = None,
) -> StorageLocation:
    """Locate a dynamic array element, or a fixed array element if fixed_size is given."""
    base = _word(slot)
    _index(index)
    kind = codec._type(element_type)
    if fixed_size is None:
        start = int.from_bytes(keccak256(_bytes(base)), "big")
    else:
        if not isinstance(fixed_size, int) or isinstance(fixed_size, bool) or fixed_size <= 0:
            raise ValueError("fixed_size must be a positive integer")
        if index >= fixed_size:
            raise ValueError("index is outside the fixed array")
        start = base
    if kind.kind in _VALUE_KINDS:
        width = _width(kind)
        word, position = divmod(index, 32 // width)
        return StorageLocation(_hex(start + word), position * width)
    return StorageLocation(_hex(start + index * _slots(kind)), 0)


def erc7201_slot(namespace: str) -> str:
    """Derive the base slot of an ERC-7201 namespaced storage structure."""
    if not isinstance(namespace, str) or not namespace:
        raise ValueError("namespace must be a non-empty string")
    first = int.from_bytes(keccak256(namespace.encode("utf-8")), "big")
    second = int.from_bytes(keccak256(_bytes(first - 1)), "big")
    return _hex(second & ~0xFF)


def decode_storage_value(word: bytes | str, value_type: str, offset: int = 0) -> Any:
    """Decode a packed elementary value from a 32-byte storage word."""
    raw = codec.hex_to_bytes(word) if isinstance(word, str) else word
    if not isinstance(raw, (bytes, bytearray)) or len(raw) != 32:
        raise ValueError("storage word must be 32 bytes")
    kind = codec._type(value_type)
    width = _width(kind)
    if not isinstance(offset, int) or isinstance(offset, bool) or offset < 0 or offset + width > 32:
        raise ValueError("storage value does not fit in the word at this offset")
    end = 32 - offset
    chunk = bytes(raw[end - width:end])
    if kind.kind == "fixedbytes":
        return chunk
    value = int.from_bytes(chunk, "big", signed=kind.kind == "int")
    if kind.kind == "bool":
        if value not in (0, 1):
            raise ValueError("invalid stored boolean")
        return bool(value)
    if kind.kind == "address":
        return to_checksum_address("0x" + chunk.hex())
    return value


def _pin(client: RpcClient, block: str | int) -> str:
    tag = normalize_block_tag(block)
    if tag.startswith("0x"):
        return tag
    if tag == "latest":
        return normalize_block_tag(client.block_number())
    raw = client.call("eth_getBlockByNumber", [tag, False])
    if not isinstance(raw, dict) or not isinstance(raw.get("number"), str):
        raise RpcError(f"block {tag} was not found")
    return normalize_block_tag(raw["number"])


def read_storage_array(
    client: RpcClient,
    contract: str,
    slot: int | str,
    element_type: str,
    start: int = 0,
    limit: int = 32,
    block: str | int = "latest",
) -> dict[str, Any]:
    """Read a bounded slice of a dynamic array of elementary storage values."""
    base = _word(slot)
    kind = codec._type(element_type)
    _width(kind)
    _index(start, "start")
    if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= 256:
        raise ValueError("limit must be an integer between 1 and 256")
    codec.encode(["address"], [contract])
    tag = _pin(client, block)
    length = int.from_bytes(get_storage(client, contract, base, tag), "big")
    cache: dict[str, bytes] = {}
    values = []
    for index in range(start, min(length, start + limit)):
        location = array_element_location(base, element_type, index)
        if location.slot not in cache:
            cache[location.slot] = get_storage(client, contract, location.slot, tag)
        try:
            values.append(decode_storage_value(cache[location.slot], element_type, location.offset))
        except ValueError as exc:
            raise RpcError(f"invalid array storage value at {location.slot}: {exc}") from exc
    return {"length": length, "start": start, "values": values, "block": tag}


def read_storage_bytes(
    client: RpcClient,
    contract: str,
    slot: int | str,
    block: str | int = "latest",
    max_length: int = 4096,
) -> bytes:
    """Read a Solidity bytes or string variable, including packed short values."""
    base = _word(slot)
    if not isinstance(max_length, int) or isinstance(max_length, bool) or max_length < 0:
        raise ValueError("max_length must be a non-negative integer")
    codec.encode(["address"], [contract])
    tag = _pin(client, block)
    head = get_storage(client, contract, base, tag)
    if (head[-1] & 1) == 0:
        length = head[-1] // 2
        if length > 31:
            raise RpcError("invalid short storage bytes length")
        value = head[:length]
    else:
        length = int.from_bytes(head, "big") // 2
        if length < 32:
            raise RpcError("invalid long storage bytes length")
        if length > max_length:
            raise RpcError(f"storage bytes length {length} exceeds limit {max_length}")
        start = int.from_bytes(keccak256(_bytes(base)), "big")
        chunks = [
            get_storage(client, contract, (start + index) % MODULUS, tag)
            for index in range((length + 31) // 32)
        ]
        value = b"".join(chunks)[:length]
    if length > max_length:
        raise RpcError(f"storage bytes length {length} exceeds limit {max_length}")
    return value
