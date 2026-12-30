"""Offline EIP-712 typed structured data hashing. No signing is performed.

Reference: https://eips.ethereum.org/EIPS/eip-712

Types follow the eth_signTypedData JSON schema. Byte values may be bytes or
0x-prefixed hex strings; integers may be Python integers or decimal/hex strings.
"""

from __future__ import annotations

import re
from typing import Any, Mapping, Sequence

from base_toolkit.codec import canonical_type, encode, hex_to_bytes
from base_toolkit.keccak import keccak256

Types = Mapping[str, Sequence[Mapping[str, str]]]

_IDENTIFIER = re.compile(r"[A-Za-z_$][A-Za-z0-9_$]*")
_TYPE = re.compile(r"([A-Za-z_$][A-Za-z0-9_$]*)((?:\[(?:[1-9][0-9]*)?\])*)")
_ATOMIC = re.compile(r"address|bool|bytes|string|bytes[1-9][0-9]?|u?int[1-9][0-9]{0,2}")
_MAX_DEPTH = 64

DOMAIN_FIELDS: tuple[tuple[str, str], ...] = (
    ("name", "string"),
    ("version", "string"),
    ("chainId", "uint256"),
    ("verifyingContract", "address"),
    ("salt", "bytes32"),
)

def _parse(kind: str, types: Types) -> tuple[str, list[int | None]]:
    if not isinstance(kind, str):
        raise ValueError("EIP-712 type must be a string")
    match = _TYPE.fullmatch(kind)
    if match is None:
        raise ValueError(f"invalid EIP-712 type {kind!r}")
    base = match.group(1)
    dimensions: list[int | None] = []
    for suffix in re.findall(r"\[([0-9]*)\]", match.group(2)):
        dimensions.append(int(suffix) if suffix else None)
    if base in types:
        if base in {"address", "bool", "bytes", "string"} or _ATOMIC.fullmatch(base) or base in {"uint", "int"}:
            raise ValueError(f"struct name conflicts with a built-in type: {base}")
    elif _ATOMIC.fullmatch(base):
        canonical_type(base)
    else:
        raise ValueError(f"unknown EIP-712 type {kind!r}")
    return base, dimensions


def _fields(primary_type: str, types: Types) -> list[tuple[str, str]]:
    if not isinstance(types, Mapping):
        raise ValueError("EIP-712 types must be an object")
    if not isinstance(primary_type, str) or primary_type not in types:
        raise ValueError(f"unknown EIP-712 struct {primary_type!r}")
    if not _IDENTIFIER.fullmatch(primary_type):
        raise ValueError(f"invalid EIP-712 struct name {primary_type!r}")
    _parse(primary_type, types)
    definition = types[primary_type]
    if not isinstance(definition, (list, tuple)):
        raise ValueError(f"EIP-712 struct {primary_type} must be a list of fields")
    fields: list[tuple[str, str]] = []
    seen: set[str] = set()
    for field in definition:
        if not isinstance(field, Mapping):
            raise ValueError(f"invalid field in EIP-712 struct {primary_type}")
        name, kind = field.get("name"), field.get("type")
        if not isinstance(name, str) or not _IDENTIFIER.fullmatch(name):
            raise ValueError(f"invalid field name in EIP-712 struct {primary_type}")
        if name in seen:
            raise ValueError(f"duplicate field {name} in EIP-712 struct {primary_type}")
        seen.add(name)
        if not isinstance(kind, str):
            raise ValueError(f"invalid type for field {primary_type}.{name}")
        _parse(kind, types)
        fields.append((name, kind))
    return fields


def encode_type(primary_type: str, types: Types) -> str:
    """Return the EIP-712 type encoding, including sorted referenced structs."""
    definitions: dict[str, list[tuple[str, str]]] = {}
    pending = [primary_type]
    while pending:
        current = pending.pop()
        if current in definitions:
            continue
        fields = _fields(current, types)
        definitions[current] = fields
        for _, kind in fields:
            base, _ = _parse(kind, types)
            if base in types and base not in definitions:
                pending.append(base)
    ordered = [primary_type] + sorted(name for name in definitions if name != primary_type)
    return "".join(
        name + "(" + ",".join(f"{kind} {field}" for field, kind in definitions[name]) + ")"
        for name in ordered
    )


def hash_type(primary_type: str, types: Types) -> bytes:
    """Return the Keccak-256 hash of a struct's type encoding."""
    return keccak256(encode_type(primary_type, types).encode("utf-8"))


def _bytes(value: Any, kind: str) -> bytes:
    if isinstance(value, str):
        return hex_to_bytes(value)
    if isinstance(value, (bytes, bytearray)):
        return bytes(value)
    raise ValueError(f"{kind} value must be bytes or 0x-prefixed hex")


def _integer(value: Any, kind: str) -> int:
    if isinstance(value, str):
        if re.fullmatch(r"-?(?:0|[1-9][0-9]*)", value):
            return int(value)
        if re.fullmatch(r"0x[0-9a-fA-F]+", value):
            return int(value[2:], 16)
        raise ValueError(f"invalid integer for {kind}")
    if not isinstance(value, int) or isinstance(value, bool):
        raise ValueError(f"{kind} value must be an integer")
    return value


def _encode_value(kind: str, value: Any, types: Types, active: tuple[int, ...]) -> bytes:
    if len(active) > _MAX_DEPTH:
        raise ValueError("EIP-712 data is nested too deeply or contains a cycle")
    base, dimensions = _parse(kind, types)
    if dimensions:
        if not isinstance(value, (list, tuple)):
            raise ValueError(f"{kind} value must be a list or tuple")
        size = dimensions[-1]
        if size is not None and len(value) != size:
            raise ValueError(f"{kind} requires {size} elements")
        # The rightmost dimension is the outermost array, as in Solidity.
        child = kind[: kind.rfind("[")]
        active = _enter(value, active)
        return keccak256(b"".join(_encode_value(child, item, types, active) for item in value))
    if base in types:
        return _hash_struct(base, value, types, active)
    if base == "string":
        if not isinstance(value, str):
            raise ValueError("string value must be a str")
        try:
            return keccak256(value.encode("utf-8"))
        except UnicodeEncodeError as exc:
            raise ValueError("string is not valid UTF-8") from exc
    if base == "bytes":
        return keccak256(_bytes(value, base))
    if base.startswith("bytes"):
        return encode([base], [_bytes(value, base)])
    if base.startswith("uint") or base.startswith("int"):
        return encode([base], [_integer(value, base)])
    return encode([base], [value])


def _enter(value: Any, active: tuple[int, ...]) -> tuple[int, ...]:
    identity = id(value)
    if identity in active:
        raise ValueError("EIP-712 data contains a cycle")
    return active + (identity,)


def _encode_data(primary_type: str, data: Mapping[str, Any], types: Types, active: tuple[int, ...]) -> bytes:
    fields = _fields(primary_type, types)
    if not isinstance(data, Mapping):
        raise ValueError(f"{primary_type} value must be an object")
    active = _enter(data, active)
    names = {name for name, _ in fields}
    missing = [name for name, _ in fields if name not in data]
    if missing:
        raise ValueError(f"missing {primary_type} fields: {', '.join(missing)}")
    extra = [str(name) for name in data if name not in names]
    if extra:
        raise ValueError(f"unexpected {primary_type} fields: {', '.join(extra)}")
    return b"".join(_encode_value(kind, data[name], types, active) for name, kind in fields)


def _hash_struct(primary_type: str, data: Mapping[str, Any], types: Types, active: tuple[int, ...]) -> bytes:
    return keccak256(hash_type(primary_type, types) + _encode_data(primary_type, data, types, active))


def encode_data(primary_type: str, data: Mapping[str, Any], types: Types) -> bytes:
    """Encode struct fields as concatenated 32-byte words, without the type hash."""
    encode_type(primary_type, types)
    return _encode_data(primary_type, data, types, ())


def hash_struct(primary_type: str, data: Mapping[str, Any], types: Types) -> bytes:
    """Return keccak256(typeHash || encodeData(data)) for one struct."""
    encode_type(primary_type, types)
    return _hash_struct(primary_type, data, types, ())


def _domain_types(domain: Mapping[str, Any], types: Types | None) -> dict[str, Sequence[Mapping[str, str]]]:
    if not isinstance(domain, Mapping):
        raise ValueError("EIP-712 domain must be an object")
    result = dict(types) if types is not None else {}
    if "EIP712Domain" not in result:
        known = dict(DOMAIN_FIELDS)
        unknown = [str(name) for name in domain if name not in known]
        if unknown:
            raise ValueError(f"unknown EIP-712 domain fields: {', '.join(unknown)}")
        result["EIP712Domain"] = [
            {"name": name, "type": kind} for name, kind in DOMAIN_FIELDS if name in domain
        ]
    return result


def domain_separator(domain: Mapping[str, Any], types: Types | None = None) -> bytes:
    """Compute the domain separator hash.

    If types does not define EIP712Domain, infer the standard domain fields
    from the keys present in domain.
    """
    return hash_struct("EIP712Domain", domain, _domain_types(domain, types))


def combine_hashes(domain_hash: bytes, message_hash: bytes) -> bytes:
    """Return keccak256(0x1901 || domain separator || message struct hash)."""
    for value in (domain_hash, message_hash):
        if not isinstance(value, bytes) or len(value) != 32:
            raise ValueError("EIP-712 component hashes must be 32 bytes")
    return keccak256(b"\x19\x01" + domain_hash + message_hash)


def hash_typed_data(typed_data: Mapping[str, Any]) -> bytes:
    """Hash a complete typed-data object containing types, primaryType, domain, and message."""
    if not isinstance(typed_data, Mapping):
        raise ValueError("typed data must be an object")
    for key in ("types", "primaryType", "domain", "message"):
        if key not in typed_data:
            raise ValueError(f"typed data is missing {key}")
    types = typed_data["types"]
    if not isinstance(types, Mapping):
        raise ValueError("EIP-712 types must be an object")
    primary = typed_data["primaryType"]
    domain = typed_data["domain"]
    separator = domain_separator(domain, types)
    if primary == "EIP712Domain":
        raise ValueError("primaryType must name a message struct, not EIP712Domain")
    return combine_hashes(separator, hash_struct(primary, typed_data["message"], types))
