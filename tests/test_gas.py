import json

import pytest

from base_toolkit.gas import (
    estimate_fees,
    l1_fee_for_unsigned_tx,
    l1_fee_upper_bound,
    operator_fee,
)
from base_toolkit.rpc import RpcClient, RpcError

ORACLE = "0x420000000000000000000000000000000000000f"


def word(value: int) -> str:
    return "0x" + format(value, "064x")


class ScriptedTransport:
    def __init__(self, handler):
        self.handler = handler
        self.calls = []

    def __call__(self, url, payload, timeout):
        body = json.loads(payload.decode())
        self.calls.append(body)
        outcome = self.handler(body)
        if isinstance(outcome, dict) and "error" in outcome:
            return json.dumps({"jsonrpc": "2.0", "id": body["id"], "error": outcome["error"]}).encode()
        return json.dumps({"jsonrpc": "2.0", "id": body["id"], "result": outcome}).encode()


def make_client(handler):
    return RpcClient("base", rpc_urls=["https://rpc.example"], transport=ScriptedTransport(handler))


def test_upper_bound_encodes_size_and_reads_oracle():
    def handler(body):
        call = body["params"][0]
        assert call["to"].lower() == ORACLE
        assert call["data"].startswith("0xf1c7a58b")
        assert int(call["data"][10:], 16) == 200
        return word(9_000_000_000)

    assert l1_fee_upper_bound(make_client(handler), 200) == 9_000_000_000


def test_get_l1_fee_encodes_unsigned_bytes():
    def handler(body):
        call = body["params"][0]
        assert call["data"].startswith("0x49948e0e")
        return word(1_234)

    assert l1_fee_for_unsigned_tx(make_client(handler), b"\x02\x03") == 1_234


def test_estimate_combines_l2_l1_and_operator_fees():
    def handler(body):
        if body["method"] == "eth_gasPrice":
            return hex(6_000_000)
        data = body["params"][0]["data"]
        if data.startswith("0xf1c7a58b"):
            return word(100)
        if data.startswith("0x275aedd2"):
            return word(7)
        raise AssertionError(body)

    estimate = estimate_fees(make_client(handler), gas_limit=21_000, unsigned_tx_size=110)
    assert estimate.l2_gas_price_wei == 6_000_000
    assert estimate.l2_execution_fee_wei == 21_000 * 6_000_000
    assert estimate.l1_data_fee_wei == 100
    assert estimate.operator_fee_wei == 7
    assert estimate.total_wei == 21_000 * 6_000_000 + 107
    assert estimate.l1_method == "getL1FeeUpperBound"


def test_estimate_uses_get_l1_fee_when_unsigned_tx_is_given():
    def handler(body):
        if body["method"] == "eth_gasPrice":
            return hex(1)
        data = body["params"][0]["data"]
        if data.startswith("0x49948e0e"):
            return word(50)
        if data.startswith("0x275aedd2"):
            return word(0)
        raise AssertionError(data)

    estimate = estimate_fees(make_client(handler), gas_limit=21_000, unsigned_tx=b"\x01")
    assert estimate.l1_method == "getL1Fee"
    assert estimate.l1_data_fee_wei == 50
    assert estimate.total_wei == 21_000 + 50


def test_operator_fee_falls_back_to_zero_when_unsupported():
    def handler(body):
        return {"error": {"code": 3, "message": "execution reverted"}}

    assert operator_fee(make_client(handler), 21_000) == 0


def test_rejects_invalid_inputs():
    client = make_client(lambda body: word(0))
    with pytest.raises(ValueError):
        estimate_fees(client, gas_limit=0)
    with pytest.raises(ValueError):
        estimate_fees(client, gas_limit=21_000, unsigned_tx=b"\x01", unsigned_tx_size=10)
    with pytest.raises(ValueError):
        l1_fee_upper_bound(client, -1)
    with pytest.raises(ValueError):
        l1_fee_for_unsigned_tx(client, b"")
