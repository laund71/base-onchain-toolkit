"""Encode and decode named EAS attestation data using a schema definition.

A schema is a comma-separated list such as
"address recipient,uint256 amount,string note". Encoded data uses the standard
Solidity ABI and follows the field order of the schema.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Mapping

from base_toolkit import codec
from base_toolkit.checksum import to_checksum_address
from base_toolkit.eas import get_attestation, get_schema, normalize_uid
from base_toolkit.rpc import RpcClient, RpcError


@dataclass(frozen=True)
class SchemaField:
    name: str
    type: str


def parse_schema(schema: str) -> tuple[SchemaField, ...]:
    """Parse an EAS schema into ordered, uniquely named fields."""
    if not isinstance(schema, str):
        raise ValueError("schema must be a string")
    if not schema.strip():
        return ()
    parts: list[str] = []
    depth = 0
    start = 0
    for index, char in enumerate(schema):
        if char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
            if depth < 0:
                raise ValueError("unbalanced parentheses in schema")
        elif char == "," and depth == 0:
            parts.append(schema[start:index])
            start = index + 1
    if depth:
        raise ValueError("unbalanced parentheses in schema")
    parts.append(schema[start:])

    fields: list[SchemaField] = []
    seen: set[str] = set()
    for part in parts:
        match = re.fullmatch(r"\s*(.+?)\s+([A-Za-z_$][A-Za-z0-9_$]*)\s*", part, re.S)
        if not match:
            raise ValueError(f"schema field must contain a type and a name: {part.strip()!r}")
        kind_text, name = match.groups()
        # Allow whitespace inside tuple types, but not parameter names.
        try:
                kind = codec.canonical_type(re.sub(r"\s*([(),\[\]])\s*", lambda match: match.group(1), kind_text.strip()))
        except ValueError as exc:
            raise ValueError(f"invalid type for schema field {name}: {exc}") from exc
        if name in seen:
            raise ValueError(f"duplicate schema field {name}")
        seen.add(name)
        fields.append(SchemaField(name, kind))
    return tuple(fields)


def _convert(kind: Any, value: Any) -> Any:
    """Convert JSON-style values, with bytes represented as hex strings."""
    if kind.kind in {"bytes", "fixedbytes"}:
        if isinstance(value, (bytes, bytearray)):
            return bytes(value)
        return codec.hex_to_bytes(value)
    if kind.kind in {"array", "fixed"}:
        if not isinstance(value, (list, tuple)):
            raise ValueError(f"{kind.canonical} requires an array")
        return [_convert(kind.elements[0], item) for item in value]
    if kind.kind == "tuple":
        if not isinstance(value, (list, tuple)) or len(value) != len(kind.elements):
            raise ValueError(f"{kind.canonical} requires an array with matching elements")
        return tuple(_convert(child, item) for child, item in zip(kind.elements, value))
    return value


def _to_json(kind: Any, value: Any) -> Any:
    if kind.kind in {"bytes", "fixedbytes"}:
        return "0x" + value.hex()
    if kind.kind == "address":
        return to_checksum_address(value)
    if kind.kind in {"array", "fixed"}:
        return [_to_json(kind.elements[0], item) for item in value]
    if kind.kind == "tuple":
        return [_to_json(child, item) for child, item in zip(kind.elements, value)]
    return value


def encode_attestation_data(schema: str, values: Mapping[str, Any]) -> str:
    """Encode a mapping of named fields as hexadecimal attestation data."""
    fields = parse_schema(schema)
    if not isinstance(values, Mapping):
        raise ValueError("attestation values must be an object of named fields")
    expected = {field.name for field in fields}
    actual = set(values)
    missing = sorted(expected - actual)
    extra = sorted(str(key) for key in actual - expected)
    if missing or extra:
        raise ValueError(f"attestation fields do not match schema; missing={missing}, unexpected={extra}")
    converted = []
    types = [field.type for field in fields]
    for field in fields:
        try:
            converted.append(_convert(codec._type(field.type), values[field.name]))
            codec.encode([field.type], [converted[-1]])
        except ValueError as exc:
            raise ValueError(f"invalid value for schema field {field.name}: {exc}") from exc
    return "0x" + codec.encode(types, converted).hex()


def decode_attestation_data(schema: str, data: bytes | str) -> dict[str, Any]:
    """Decode canonical ABI attestation data into JSON-serializable named fields."""
    fields = parse_schema(schema)
    raw = codec.hex_to_bytes(data) if isinstance(data, str) else data
    if not isinstance(raw, (bytes, bytearray)):
        raise ValueError("attestation data must be bytes or 0x-prefixed hex")
    raw = bytes(raw)
    types = [field.type for field in fields]
    values = codec.decode(types, raw)
    if codec.encode(types, values) != raw:
        raise ValueError("attestation data is not canonically encoded")
    return {
        field.name: _to_json(codec._type(field.type), value)
        for field, value in zip(fields, values)
    }


def get_decoded_attestation(client: RpcClient, uid: str) -> dict[str, Any] | None:
    """Read an attestation, fetch its schema, and decode its data."""
    uid = normalize_uid(uid)
    attestation = get_attestation(client, uid)
    if attestation is None:
        return None
    schema = get_schema(client, attestation.schema)
    if schema is None:
        raise RpcError(f"schema {attestation.schema} for attestation {uid} was not found")
    try:
        decoded = decode_attestation_data(schema.schema, attestation.data)
    except ValueError as exc:
        raise RpcError(f"could not decode attestation {uid}: {exc}") from exc
    return {
        "uid": attestation.uid,
        "schema": attestation.schema,
        "schema_definition": schema.schema,
        "attester": to_checksum_address(attestation.attester),
        "recipient": to_checksum_address(attestation.recipient),
        "time": attestation.time,
        "expiration_time": attestation.expiration_time,
        "revoked": attestation.revoked,
        "data": decoded,
    }
