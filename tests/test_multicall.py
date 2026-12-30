import json

import pytest

from base_toolkit.checksum import is_checksum_address
from base_toolkit.codec import encode_call
from base_toolkit.multicall import (
    AGGREGATE3_SELECTOR,
    MULTICALL3_ADDRESS,
    Multicall3Call,
    Multicall3Result,
    MulticallError,
    aggregate3,
    decode_aggregate3,
    decode_aggregate3_call,
    encode_aggregate3,
)
from base_toolkit.rpc import RpcClient, RpcError

A = "0x" + "11" * 20
B = "0x" + "22" * 20


def w(value: int) -> bytes:
    return value.to_bytes(32, "big")


def addr(value: str) -> bytes:
    return bytes(12) + bytes.fromhex(value[2:])


def first_call() -> bytes:
    return b"".join([
        addr(A), w(1), w(0x60), w(4),
        bytes.fromhex("313ce567") + bytes(28),
    ])


REQUEST = b"".join([
    w(0x20), w(2),
    w(0x40), w(0xE0),
    first_call(),
    addr(B), w(0), w(0x60), w(0),
])

RESPONSE = b"".join([
    w(0x20), w(2),
    w(0x40), w(0xC0),
    w(1), w(0x40), w(32), w(6),
    w(0), w(0x40), w(2), bytes.fromhex("dead") + bytes(30),
])

CALLS = [
    Multicall3Call(A, encode_call("decimals()"), allow_failure=True),
    Multicall3Call(B, b""),
]


def make_client(result=None, error=None, network="base"):
    requests = []

    def transport(url, payload, timeout):
        request = json.loads(payload)
        requests.append(request)
        body = {"jsonrpc": "2.0", "id": request["id"]}
        if error is not None:
            body["error"] = {"code": 3, "message": error}
        else:
            body["result"] = result if not isinstance(result, bytes) else "0x" + result.hex()
        return json.dumps(body).encode()

    return RpcClient(network, transport=transport), requests


def test_encode_known_abi_layout() -> None:
    assert MULTICALL3_ADDRESS == "0xcA11bde05977b3631167028862bE2a173976CA11"
    assert is_checksum_address(MULTICALL3_ADDRESS)
    assert AGGREGATE3_SELECTOR == "0x82ad56cb"
    encoded = encode_aggregate3(CALLS)
    assert encoded == "0x82ad56cb" + REQUEST.hex()
    decoded = decode_aggregate3_call(encoded)
    assert encode_aggregate3(decoded) == encoded
    assert decoded[0].allow_failure is True
    assert decoded[1].call_data == b""


def test_empty_tuple_and_mapping_inputs() -> None:
    assert encode_aggregate3([]) == "0x82ad56cb" + (w(32) + w(0)).hex()
    assert decode_aggregate3(w(32) + w(0)) == []
    expected = encode_aggregate3([Multicall3Call(A, bytes([1]), True)])
    assert encode_aggregate3([(A, True, "0x01")]) == expected
    assert encode_aggregate3([{"target": A, "call_data": "0x01", "allow_failure": True}]) == expected


def test_decode_known_return_layout() -> None:
    results = decode_aggregate3(RESPONSE)
    assert results == [Multicall3Result(True, w(6)), Multicall3Result(False, bytes.fromhex("dead"))]
    assert decode_aggregate3("0x" + RESPONSE.hex()) == results
    assert results[0].decode(["uint8"]) == (6,)
    with pytest.raises(MulticallError):
        results[1].decode(["uint8"])


@pytest.mark.parametrize("network", ["base", "base-sepolia"])
def test_aggregate3_read_only_and_surfaces_allowed_failure(network: str) -> None:
    response = b"".join([
        w(0x20), w(2),
        w(0x40), w(0xC0),
        w(0), w(0x40), w(2), bytes.fromhex("dead") + bytes(30),
        w(1), w(0x40), w(32), w(6),
    ])
    client, requests = make_client(response, network=network)
    results = aggregate3(client, CALLS, block=123)
    assert [result.success for result in results] == [False, True]
    assert results[0].return_data == bytes.fromhex("dead")
    assert len(requests) == 1
    assert requests[0]["method"] == "eth_call"
    assert requests[0]["params"] == [
        {"to": MULTICALL3_ADDRESS, "data": "0x82ad56cb" + REQUEST.hex()},
        "0x7b",
    ]


def test_disallowed_failure_and_reverted_batch() -> None:
    client, _ = make_client(RESPONSE)
    with pytest.raises(MulticallError, match="subcall 1"):
        aggregate3(client, CALLS[:1] + [Multicall3Call(B, b"", False)])

    client, _ = make_client(error="execution reverted")
    with pytest.raises(RpcError, match="execution reverted"):
        aggregate3(client, CALLS)


@pytest.mark.parametrize("result", ["0x", RESPONSE[:64], RESPONSE[:-40], w(32) + w(0)])
def test_bad_or_mismatched_responses(result) -> None:
    client, _ = make_client(result)
    with pytest.raises(RpcError):
        aggregate3(client, CALLS)


@pytest.mark.parametrize(
    "calls",
    [
        "0x",
        [Multicall3Call("0x1234", b"")],
        [Multicall3Call(A, "0x123")],
        [Multicall3Call(A, b"", 1)],
        [{"call_data": "0x"}],
        [{"target": A, "extra": True}],
    ],
)
def test_invalid_calls_do_not_reach_rpc(calls) -> None:
    client, requests = make_client(RESPONSE)
    with pytest.raises(ValueError):
        aggregate3(client, calls)
    assert requests == []


def test_decode_call_rejects_wrong_selector() -> None:
    with pytest.raises(ValueError, match="selector"):
        decode_aggregate3_call(encode_call("decimals()"))
