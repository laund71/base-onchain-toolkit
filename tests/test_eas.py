import json

import pytest

from base_toolkit.eas import (
    decode_attestation,
    decode_schema,
    get_attestation,
    get_schema,
    is_attestation_valid,
    normalize_uid,
)
from base_toolkit.rpc import RpcClient

UID = "0x" + "11" * 32
SCHEMA = "0x" + "22" * 32
RECIPIENT = "0x5810557e386229a169c330e99a032952f468dc49"
ATTESTER = "0x4200000000000000000000000000000000000021"


def word(value: int) -> str:
    return format(value, "064x")


def word_bytes32(value: str) -> str:
    return value[2:].lower()


def word_address(address: str) -> str:
    return address[2:].lower().rjust(64, "0")


def encode_attestation(*, prefix: bool = True, uid: str = UID, revoked: int = 0, payload: bytes = b"ok") -> str:
    head = "".join(
        [
            word_bytes32(uid),
            word_bytes32(SCHEMA),
            word(100),
            word(0),
            word(revoked),
            word_bytes32("0x" + "00" * 32),
            word_address(RECIPIENT),
            word_address(ATTESTER),
            word(1),
            word(10 * 32),
        ]
    )
    padded = payload.hex().ljust(((len(payload) + 31) // 32) * 64, "0")
    tail = word(len(payload)) + padded
    body = head + tail
    if prefix:
        body = word(32) + body
    return "0x" + body


def encode_schema(schema: str = "bool trusted") -> str:
    raw = schema.encode()
    head = "".join(
        [
            word_bytes32(SCHEMA),
            word_address(ATTESTER),
            word(1),
            word(4 * 32),
        ]
    )
    padded = raw.hex().ljust(((len(raw) + 31) // 32) * 64, "0")
    return "0x" + word(32) + head + word(len(raw)) + padded


class ScriptedTransport:
    def __init__(self, handler):
        self.handler = handler
        self.calls = []

    def __call__(self, url, payload, timeout):
        body = json.loads(payload.decode())
        self.calls.append(body)
        result = self.handler(body)
        return json.dumps({"jsonrpc": "2.0", "id": body["id"], "result": result}).encode()


def test_normalize_uid():
    assert normalize_uid(UID.upper().replace("0X", "0x")) == UID
    with pytest.raises(ValueError):
        normalize_uid("0x1234")


def test_decode_attestation_with_offset_prefix():
    attestation = decode_attestation(encode_attestation())
    assert attestation is not None
    assert attestation.uid == UID
    assert attestation.schema == SCHEMA
    assert attestation.time == 100
    assert attestation.recipient == RECIPIENT
    assert attestation.attester == ATTESTER
    assert attestation.revocable is True
    assert attestation.revoked is False
    assert attestation.data == b"ok"


def test_decode_revoked_attestation_without_prefix():
    attestation = decode_attestation(encode_attestation(prefix=False, revoked=55))
    assert attestation is not None
    assert attestation.revoked is True
    assert attestation.revocation_time == 55


def test_missing_attestation_is_none():
    assert decode_attestation(encode_attestation(uid="0x" + "00" * 32)) is None


def test_decode_schema():
    schema = decode_schema(encode_schema())
    assert schema is not None
    assert schema.uid == SCHEMA
    assert schema.schema == "bool trusted"
    assert schema.revocable is True


def test_get_attestation_calls_eas_predeploy():
    def handler(body):
        call = body["params"][0]
        assert call["to"].lower() == "0x4200000000000000000000000000000000000021"
        assert call["data"].startswith("0xa3112a64")
        assert call["data"].endswith(UID[2:])
        return encode_attestation()

    client = RpcClient("base", rpc_urls=("https://example.invalid",), transport=ScriptedTransport(handler))
    attestation = get_attestation(client, UID)
    assert attestation is not None
    assert attestation.uid == UID


def test_validity_and_schema_calls():
    def handler(body):
        call = body["params"][0]
        data = call["data"]
        if data.startswith("0xe30bb563"):
            assert call["to"].lower() == "0x4200000000000000000000000000000000000021"
            return "0x" + word(1)
        assert data.startswith("0xa2ea7c6e")
        assert call["to"].lower() == "0x4200000000000000000000000000000000000020"
        return encode_schema("uint256 score")

    client = RpcClient("base-sepolia", rpc_urls=("https://example.invalid",), transport=ScriptedTransport(handler))
    assert is_attestation_valid(client, UID) is True
    schema = get_schema(client, SCHEMA)
    assert schema is not None
    assert schema.schema == "uint256 score"
