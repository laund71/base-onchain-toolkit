import json

import pytest

from base_toolkit.rpc import (
    RpcClient,
    RpcError,
    eth_to_wei,
    from_hex,
    gwei_to_wei,
    to_hex,
    wei_to_eth,
    wei_to_gwei,
)


def test_hex_round_trip():
    assert to_hex(0) == "0x0"
    assert to_hex(8453) == "0x2105"
    assert from_hex("0x2105") == 8453
    assert from_hex("0x") == 0
    assert from_hex(7) == 7


def test_hex_rejects_bad_input():
    with pytest.raises(ValueError):
        to_hex(-1)
    with pytest.raises(ValueError):
        from_hex("2105")
    with pytest.raises(ValueError):
        from_hex("0xzz")


def test_unit_conversions():
    assert wei_to_eth(10**18) == 1
    assert eth_to_wei("1.5") == 15 * 10**17
    assert wei_to_gwei(10**9) == 1
    assert gwei_to_wei("0.005") == 5_000_000
    assert eth_to_wei(0) == 0


def test_unit_conversions_reject_excess_precision_and_negatives():
    with pytest.raises(ValueError):
        eth_to_wei("0.0000000000000000001")
    with pytest.raises(ValueError):
        gwei_to_wei("-1")
    with pytest.raises(ValueError):
        wei_to_eth(-1)


class FakeTransport:
    def __init__(self, responses):
        self.responses = responses
        self.calls = []

    def __call__(self, url, payload, timeout):
        self.calls.append((url, json.loads(payload.decode("utf-8")), timeout))
        response = self.responses[url]
        if isinstance(response, Exception):
            raise response
        if isinstance(response, (bytes, bytearray)):
            return bytes(response)
        return json.dumps(response).encode("utf-8")


def test_successful_call_uses_first_endpoint():
    transport = FakeTransport(
        {
            "https://mainnet.base.org": {"jsonrpc": "2.0", "id": 1, "result": "0x2105"},
            "https://base-rpc.publicnode.com": {"jsonrpc": "2.0", "id": 1, "result": "0x1"},
        }
    )
    client = RpcClient("base", transport=transport)
    assert client.chain_id() == 8453
    assert transport.calls[0][0] == "https://mainnet.base.org"
    assert transport.calls[0][1]["method"] == "eth_chainId"
    assert len(transport.calls) == 1


def test_fallback_when_first_endpoint_fails():
    transport = FakeTransport(
        {
            "https://sepolia.base.org": OSError("connection refused"),
            "https://base-sepolia-rpc.publicnode.com": {
                "jsonrpc": "2.0",
                "id": 1,
                "result": "0x14a34",
            },
        }
    )
    client = RpcClient("base-sepolia", transport=transport)
    assert client.chain_id() == 84532
    assert [call[0] for call in transport.calls] == [
        "https://sepolia.base.org",
        "https://base-sepolia-rpc.publicnode.com",
    ]


def test_all_endpoints_fail():
    transport = FakeTransport(
        {
            "https://a.example": OSError("down"),
            "https://b.example": b"not-json",
        }
    )
    client = RpcClient("base", rpc_urls=["https://a.example", "https://b.example"], transport=transport)
    with pytest.raises(RpcError, match="all RPC endpoints failed"):
        client.block_number()


def test_json_rpc_error_does_not_fall_back():
    transport = FakeTransport(
        {
            "https://mainnet.base.org": {
                "jsonrpc": "2.0",
                "id": 1,
                "error": {"code": 3, "message": "execution reverted"},
            },
            "https://base-rpc.publicnode.com": {"jsonrpc": "2.0", "id": 1, "result": "0x0"},
        }
    )
    client = RpcClient("base", transport=transport)
    with pytest.raises(RpcError, match="execution reverted"):
        client.eth_call("0x420000000000000000000000000000000000000F", "0x")
    assert len(transport.calls) == 1


def test_balance_and_nonce_helpers_decode_hex():
    transport = FakeTransport(
        {
            "https://mainnet.base.org": {"jsonrpc": "2.0", "id": 1, "result": "0xde0b6b3a7640000"},
        }
    )
    client = RpcClient("base", rpc_urls=["https://mainnet.base.org"], transport=transport)
    address = "0x5810557e386229a169c330e99a032952f468dc49"
    assert client.get_balance(address) == 10**18
    assert transport.calls[-1][1]["params"] == [address, "latest"]
