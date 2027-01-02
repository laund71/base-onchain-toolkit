import json

import pytest

from base_toolkit.codec import decode_call, encode, function_selector
from base_toolkit.rpc import RpcClient, RpcError
from base_toolkit.safe import SENTINEL_MODULES, get_safe

SAFE = "0x" + "11" * 20
A = "0x" + "aa" * 20
B = "0x" + "bb" * 20
C = "0x" + "cc" * 20
M1 = "0x" + "21" * 20
M2 = "0x" + "22" * 20


def make_client(**options):
    calls = []

    def transport(url, payload, timeout):
        req = json.loads(payload)
        method = req["method"]
        params = req["params"]
        if method == "eth_blockNumber":
            result = "0x2a"
        elif method == "eth_getBlockByNumber":
            calls.append(("block", params[0]))
            result = {"number": "0x29"}
        elif method == "eth_getBalance":
            assert params[0].lower() == SAFE
            calls.append((method, params[1]))
            result = options.get("balance", "0x64")
        else:
            assert method == "eth_call"
            assert params[0]["to"].lower() == SAFE
            data = params[0]["data"]
            selector = data[:10]
            calls.append((selector, params[1]))
            simple = {
                "getOwners()": ("address[]", options.get("owners", [A, B])),
                "getThreshold()": ("uint256", options.get("threshold", 2)),
                "nonce()": ("uint256", 7),
                "VERSION()": ("string", "1.4.1"),
            }
            result = None
            for signature, (kind, value) in simple.items():
                if selector == function_selector(signature):
                    result = "0x" + encode([kind], [value]).hex()
            if selector == function_selector("getModulesPaginated(address,uint256)"):
                start, size = decode_call("getModulesPaginated(address,uint256)", data)
                assert size == options.get("page_size", 1)
                pages = options.get("pages", {
                    SENTINEL_MODULES: ([M1], M1),
                    M1.lower(): ([M2], SENTINEL_MODULES),
                })
                page, following = pages[start.lower()]
                result = "0x" + encode(["address[]", "address"], [page, following]).hex()
            if options.get("empty"):
                result = "0x"
        return json.dumps({"jsonrpc": "2.0", "id": req["id"], "result": result}).encode()

    return RpcClient("base", rpc_urls=["https://example.invalid"], transport=transport), calls


def test_safe_snapshot_and_paginated_modules():
    client, calls = make_client()
    result = get_safe(client, SAFE, owner=A, page_size=1)
    assert [owner.lower() for owner in result["owners"]] == [A, B]
    assert [module.lower() for module in result["modules"]] == [M1, M2]
    assert result["threshold"] == 2
    assert result["nonce"] == 7
    assert result["balance_wei"] == 100
    assert result["version"] == "1.4.1"
    assert result["initialized"] is True
    assert result["is_owner"] is True
    assert result["block"] == "0x2a"
    assert all(block == "0x2a" for _, block in calls)
    json.dumps(result)


def test_finalized_snapshot_and_non_owner():
    client, calls = make_client(page_size=50, pages={SENTINEL_MODULES: ([], SENTINEL_MODULES)})
    result = get_safe(client, SAFE, block="finalized", owner=C)
    assert result["block"] == "0x29"
    assert result["modules"] == []
    assert result["is_owner"] is False


def test_uninitialized_safe():
    client, _ = make_client(owners=[], threshold=0)
    result = get_safe(client, SAFE, block=1, page_size=1)
    assert result["initialized"] is False


@pytest.mark.parametrize("options", [
    {"threshold": 0},
    {"threshold": 3},
    {"owners": [], "threshold": 1},
    {"owners": [A, A]},
    {"owners": ["0x" + "00" * 20], "threshold": 1},
    {"balance": "0x"},
    {"balance": None},
    {"empty": True},
    {"pages": {SENTINEL_MODULES: ([M1], M1), M1: ([M2], M1)}},
    {"pages": {SENTINEL_MODULES: ([M1], M1), M1: ([M1], SENTINEL_MODULES)}},
    {"pages": {SENTINEL_MODULES: ([M1, M2], SENTINEL_MODULES)}},
])
def test_invalid_safe_responses(options):
    client, _ = make_client(**options)
    with pytest.raises(RpcError):
        get_safe(client, SAFE, page_size=1)


def test_invalid_arguments_make_no_calls():
    client, calls = make_client()
    for kwargs in [{"owner": "bad"}, {"page_size": 0}, {"page_size": True}, {"block": "bad"}]:
        with pytest.raises(ValueError):
            get_safe(client, SAFE, **kwargs)
    assert calls == []
