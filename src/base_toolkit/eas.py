"""Read-only Ethereum Attestation Service lookups on Base.

EAS and the schema registry are OP Stack predeploys:
https://docs.base.org/base-chain/network-information/base-contracts
"""

from __future__ import annotations

from dataclasses import dataclass

from base_toolkit.abi import normalize_address
from base_toolkit.networks import EAS, SCHEMA_REGISTRY
from base_toolkit.rpc import RpcClient

SELECTOR_GET_ATTESTATION = "a3112a64"
SELECTOR_IS_ATTESTATION_VALID = "e30bb563"
SELECTOR_GET_SCHEMA = "a2ea7c6e"

ZERO_UID = "0x" + "00" * 32


def normalize_uid(uid: str) -> str:
    """Return a lowercase 0x-prefixed 32-byte identifier."""
    if not isinstance(uid, str):
        raise ValueError("uid must be a string")
    value = uid.strip()
    if not value.startswith(("0x", "0X")):
        raise ValueError(f"uid must start with 0x: {uid!r}")
    body = value[2:]
    if len(body) != 64:
        raise ValueError(f"uid must be 32 bytes: {uid!r}")
    try:
        int(body, 16)
    except ValueError as exc:
        raise ValueError(f"uid is not hex: {uid!r}") from exc
    return "0x" + body.lower()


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


def _word(raw: bytes, index: int) -> bytes:
    start = index * 32
    end = start + 32
    if len(raw) < end:
        raise ValueError("ABI data is shorter than the requested word")
    return raw[start:end]


def _uint(raw: bytes, index: int) -> int:
    return int.from_bytes(_word(raw, index), "big")


def _address_word(word: bytes) -> str:
    return normalize_address("0x" + word[-20:].hex())


def _dynamic_bytes(raw: bytes, offset: int) -> bytes:
    if offset + 32 > len(raw):
        raise ValueError("dynamic bytes offset is out of range")
    length = int.from_bytes(raw[offset : offset + 32], "big")
    start = offset + 32
    end = start + length
    if end > len(raw):
        raise ValueError("dynamic bytes length is out of range")
    return raw[start:end]


def _tuple_body(data: str, head_words: int) -> bytes:
    """Drop the leading offset used when a returned struct is dynamic."""
    raw = _payload(data)
    if len(raw) >= 32 and int.from_bytes(raw[0:32], "big") == 32 and len(raw) >= 32 + head_words * 32:
        return raw[32:]
    return raw


@dataclass(frozen=True)
class Attestation:
    uid: str
    schema: str
    time: int
    expiration_time: int
    revocation_time: int
    ref_uid: str
    recipient: str
    attester: str
    revocable: bool
    data: bytes

    @property
    def revoked(self) -> bool:
        return self.revocation_time != 0


@dataclass(frozen=True)
class SchemaRecord:
    uid: str
    resolver: str
    revocable: bool
    schema: str


def decode_attestation(data: str) -> Attestation | None:
    """Decode getAttestation output. A zero uid means the attestation is absent."""
    raw = _tuple_body(data, 10)
    if len(raw) < 10 * 32:
        raise ValueError("attestation data is shorter than the ABI head")
    uid = "0x" + _word(raw, 0).hex()
    if uid == ZERO_UID:
        return None
    data_offset = _uint(raw, 9)
    return Attestation(
        uid=uid,
        schema="0x" + _word(raw, 1).hex(),
        time=_uint(raw, 2),
        expiration_time=_uint(raw, 3),
        revocation_time=_uint(raw, 4),
        ref_uid="0x" + _word(raw, 5).hex(),
        recipient=_address_word(_word(raw, 6)),
        attester=_address_word(_word(raw, 7)),
        revocable=_uint(raw, 8) != 0,
        data=_dynamic_bytes(raw, data_offset),
    )


def decode_schema(data: str) -> SchemaRecord | None:
    """Decode getSchema output. A zero uid means the schema is absent."""
    raw = _tuple_body(data, 4)
    if len(raw) < 4 * 32:
        raise ValueError("schema data is shorter than the ABI head")
    uid = "0x" + _word(raw, 0).hex()
    if uid == ZERO_UID:
        return None
    schema_offset = _uint(raw, 3)
    schema_bytes = _dynamic_bytes(raw, schema_offset)
    return SchemaRecord(
        uid=uid,
        resolver=_address_word(_word(raw, 1)),
        revocable=_uint(raw, 2) != 0,
        schema=schema_bytes.decode("utf-8", errors="replace"),
    )


def _uid_call(selector: str, uid: str) -> str:
    return "0x" + selector + normalize_uid(uid)[2:]


def get_attestation(client: RpcClient, uid: str) -> Attestation | None:
    """Read one attestation from the Base EAS predeploy."""
    raw = client.eth_call(EAS, _uid_call(SELECTOR_GET_ATTESTATION, uid))
    return decode_attestation(raw)


def is_attestation_valid(client: RpcClient, uid: str) -> bool:
    """Return the EAS isAttestationValid result for a uid."""
    raw = client.eth_call(EAS, _uid_call(SELECTOR_IS_ATTESTATION_VALID, uid))
    payload = _payload(raw)
    if len(payload) < 32:
        raise ValueError("validity response is shorter than one ABI word")
    return int.from_bytes(payload[:32], "big") != 0


def get_schema(client: RpcClient, uid: str) -> SchemaRecord | None:
    """Read one schema from the Base EAS schema registry predeploy."""
    raw = client.eth_call(SCHEMA_REGISTRY, _uid_call(SELECTOR_GET_SCHEMA, uid))
    return decode_schema(raw)
