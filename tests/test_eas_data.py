import json

import pytest

from base_toolkit.codec import encode, function_selector
from base_toolkit.eas_data import (
    decode_attestation_data,
    encode_attestation_data,
    get_decoded_attestation,
    parse_schema,
)
from base_toolkit.networks import EAS, SCHEMA_REGISTRY
from base_toolkit.rpc import RpcClient, RpcError

ADDRESS = "0x" + "ab" * 20
UID = "0x" + "11" * 32
SCHEMA_ID = "0x" + "22" * 32
SCHEMA = "address recipient,int16 score,bytes payload,(string,bytes2[])[] entries"


def test_named_round_trip_uses_schema_order():
    values = {
        "entries": [["hello", ["0x1234", "0xabcd"]]],
        "payload": "0x00ff",
        "score": -5,
        "recipient": ADDRESS,
    }
    encoded = encode_attestation_data(SCHEMA, values)
    expected = encode(
        ["address", "int16", "bytes", "(string,bytes2[])[]"],
        [ADDRESS, -5, b"\x00\xff", [("hello", [b"\x12\x34", b"\xab\xcd"])]],
    )
    assert encoded == "0x" + expected.hex()
    decoded = decode_attestation_data(SCHEMA, encoded)
    assert list(decoded) == ["recipient", "score", "payload", "entries"]
    assert decoded["recipient"].lower() == ADDRESS
    assert decoded["score"] == -5
    assert decoded["entries"] == values["entries"]
    assert encode_attestation_data(SCHEMA, decoded) == encoded
    json.dumps(decoded)


def test_empty_and_alias_types():
    assert parse_schema("  ") == ()
    assert encode_attestation_data("", {}) == "0x"
    assert decode_attestation_data("", "0x") == {}
    fields = parse_schema("uint count, (address, string)[2] pairs")
    assert [(f.name, f.type) for f in fields] == [
        ("count", "uint256"), ("pairs", "(address,string)[2]")
    ]


@pytest.mark.parametrize("schema", [
    "uint256",
    "uint256 a,",
    "uint256 a,bool a",
    "uint7 a",
    "(uint256,bool a",
    "uint256 a)",
    "uint 256 a",
    None,
])
def test_invalid_schemas(schema):
    with pytest.raises(ValueError):
        parse_schema(schema)


@pytest.mark.parametrize("values", [
    {},
    {"a": 1, "b": 2},
    {"a": True},
    {"a": -1},
    [1],
])
def test_invalid_values(values):
    with pytest.raises(ValueError):
        encode_attestation_data("uint256 a", values)


def test_reject_noncanonical_or_truncated_data():
    encoded = encode_attestation_data("string note", {"note": "hello"})
    with pytest.raises(ValueError, match="canonically"):
        decode_attestation_data("string note", encoded + "00" * 32)
    with pytest.raises(ValueError):
        decode_attestation_data("string note", encoded[:-2])
    with pytest.raises(ValueError, match="field note"):
        encode_attestation_data("bytes note", {"note": "not hex"})


def make_client(attestation=None, schema_exists=True):
    payload = bytes.fromhex(encode_attestation_data("bool trusted", {"trusted": True})[2:])
    att = (
        bytes.fromhex(UID[2:]),
        bytes.fromhex(SCHEMA_ID[2:]),
        100, 0, 0, bytes(32), ADDRESS, ADDRESS, True, payload,
    )
    att_type = "(bytes32,bytes32,uint64,uint64,uint64,bytes32,address,address,bool,bytes)"
    schema_type = "(bytes32,address,bool,string)"

    def transport(url, body, timeout):
        req = json.loads(body)
        call = req["params"][0]
        if call["data"].startswith(function_selector("getAttestation(bytes32)")):
            assert call["to"].lower() == EAS.lower()
            if attestation == "missing":
                result = "0x" + bytes(32 + 11 * 32).hex()
                # Return an empty struct with a valid outer offset.
                empty = (bytes(32), bytes(32), 0, 0, 0, bytes(32), ADDRESS, ADDRESS, False, b"")
                result = "0x" + encode([att_type], [empty]).hex()
            else:
                result = "0x" + encode([att_type], [att]).hex()
        else:
            assert call["to"].lower() == SCHEMA_REGISTRY.lower()
            record = (
                bytes.fromhex(SCHEMA_ID[2:]) if schema_exists else bytes(32),
                ADDRESS, True, "bool trusted" if schema_exists else "",
            )
            result = "0x" + encode([schema_type], [record]).hex()
        return json.dumps({"jsonrpc": "2.0", "id": req["id"], "result": result}).encode()

    return RpcClient("base", rpc_urls=["https://example.invalid"], transport=transport)


def test_fetch_and_decode_attestation():
    result = get_decoded_attestation(make_client(), UID)
    assert result["data"] == {"trusted": True}
    assert result["schema_definition"] == "bool trusted"
    assert result["revoked"] is False
    assert get_decoded_attestation(make_client("missing"), UID) is None
    with pytest.raises(RpcError, match="was not found"):
        get_decoded_attestation(make_client(schema_exists=False), UID)
