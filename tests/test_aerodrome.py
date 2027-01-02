import json

import pytest

from base_toolkit.aerodrome import find_aerodrome_pool, get_aerodrome_pool, minimum_output
from base_toolkit.codec import decode_call, encode, function_selector
from base_toolkit.rpc import RpcClient, RpcError

POOL = "0x" + "11" * 20
FACTORY = "0x" + "22" * 20
A = "0x" + "aa" * 20
B = "0x" + "bb" * 20
C = "0x" + "cc" * 20


def make_client(**options):
    calls = []
    stable = options.get("stable", False)

    def transport(url, payload, timeout):
        req = json.loads(payload)
        method = req["method"]
        if method == "eth_blockNumber":
            result = "0x10"
        elif method == "eth_getBlockByNumber":
            result = {"number": "0x0f"}
        else:
            assert method == "eth_call"
            call, block = req["params"]
            data = call["data"]
            target = call["to"].lower()
            calls.append((target, data[:10], block))
            if data[:10] == function_selector("getPool(address,address,bool)"):
                assert target == FACTORY
                a, b, flag = decode_call("getPool(address,address,bool)", data)
                assert (a, b) == (A, B)
                result = encode(["address"], [POOL if flag else "0x" + "00" * 20])
            elif data[:10] == function_selector("metadata()"):
                assert target == POOL
                result = encode(
                    ["uint256", "uint256", "uint256", "uint256", "bool", "address", "address"],
                    [10**18, 10**6, 2**120, 3_000_000, stable, A, options.get("token1", B)],
                )
            elif data[:10] == function_selector("factory()"):
                assert target == POOL
                result = encode(["address"], [FACTORY])
            elif data[:10] == function_selector("getFee(address,bool)"):
                assert target == FACTORY
                assert decode_call("getFee(address,bool)", data) == (POOL, stable)
                result = encode(["uint256"], [options.get("fee", 5 if stable else 30)])
            elif data[:10] == function_selector("getAmountOut(uint256,address)"):
                assert target == POOL
                amount, token = decode_call("getAmountOut(uint256,address)", data)
                assert amount == 1000
                assert token == B
                result = encode(["uint256"], [2001])
            else:
                raise AssertionError(data)
            result = "0x" if options.get("empty") else "0x" + result.hex()
        return json.dumps({"jsonrpc": "2.0", "id": req["id"], "result": result}).encode()

    return RpcClient("base", rpc_urls=["https://example.invalid"], transport=transport), calls


def test_factory_discovery():
    client, _ = make_client()
    assert find_aerodrome_pool(client, FACTORY, A, B, stable=True).lower() == POOL
    assert find_aerodrome_pool(client, FACTORY, A, B, stable=False) is None
    with pytest.raises(ValueError):
        find_aerodrome_pool(client, FACTORY, A, A)


@pytest.mark.parametrize("stable,curve,fee", [(False, "volatile", 30), (True, "stable", 5)])
def test_pool_and_reverse_quote(stable, curve, fee):
    client, calls = make_client(stable=stable)
    result = get_aerodrome_pool(client, POOL, token_in=B, amount_in=1000, slippage_bps=100)
    assert result["reserve0"] == 2**120
    assert result["decimal_scale1"] == 10**6
    assert result["curve"] == curve
    assert result["fee_bps"] == fee
    quote = result["quote"]
    assert quote["token_out"].lower() == A
    assert quote["amount_out"] == 2001
    assert quote["minimum_output"] == 1980
    assert len(calls) == 4
    assert {block for _, _, block in calls} == {"0x10"}


def test_pool_without_quote():
    client, calls = make_client()
    result = get_aerodrome_pool(client, POOL, block="safe")
    assert "quote" not in result
    assert result["block"] == "0xf"
    assert len(calls) == 3


@pytest.mark.parametrize("kwargs", [
    {"token_in": A},
    {"amount_in": 1},
    {"token_in": A, "amount_in": 0},
    {"token_in": A, "amount_in": True},
    {"slippage_bps": -1},
    {"slippage_bps": 10001},
])
def test_invalid_quote_arguments(kwargs):
    client, calls = make_client()
    with pytest.raises(ValueError):
        get_aerodrome_pool(client, POOL, **kwargs)
    assert calls == []


def test_wrong_token_and_invalid_responses():
    client, calls = make_client()
    with pytest.raises(ValueError, match="not a token"):
        get_aerodrome_pool(client, POOL, token_in=C, amount_in=1000)
    assert len(calls) == 1
    for options in [{"empty": True}, {"fee": 10001}, {"token1": A}]:
        client, _ = make_client(**options)
        with pytest.raises(RpcError):
            get_aerodrome_pool(client, POOL)


def test_slippage_boundaries():
    assert minimum_output(123, 0) == 123
    assert minimum_output(123, 10000) == 0
