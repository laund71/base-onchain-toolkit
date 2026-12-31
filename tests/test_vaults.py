import json

import pytest

from base_toolkit.codec import decode_call, encode, function_selector
from base_toolkit.rpc import RpcClient, RpcError
from base_toolkit.vaults import (
    convert_to_assets,
    convert_to_shares,
    get_vault_state,
    max_deposit,
    preview_assets_offline,
    preview_deposit,
    preview_redeem,
    preview_shares_offline,
)

VAULT = "0x" + "11" * 20
ASSET = "0x" + "ab" * 20
RECEIVER = "0x" + "cd" * 20


def h(types, values) -> str:
    return "0x" + encode(types, values).hex()


def make_client(responses):
    requests = []
    indexed = {}
    for signature, response in responses.items():
        indexed[function_selector(signature.split("(")[0] + "(" + signature.split("(", 1)[1])] = response

    def transport(url, payload, timeout):
        request = json.loads(payload)
        requests.append(request)
        assert request["method"] == "eth_call"
        data = request["params"][0]["data"]
        selector = data[:10]
        if selector not in indexed:
            return json.dumps({"jsonrpc": "2.0", "id": request["id"], "error": {"message": "execution reverted"}}).encode()
        response = indexed[selector]
        if callable(response):
            response = response(data)
        return json.dumps({"jsonrpc": "2.0", "id": request["id"], "result": response}).encode()

    client = RpcClient("base", rpc_urls=["https://example.invalid"], transport=transport)
    return client, requests


def vault_responses():
    return {
        "asset()": h(["address"], [ASSET]),
        "totalAssets()": h(["uint256"], [2_000_000]),
        "totalSupply()": h(["uint256"], [1_000_000]),
        "decimals()": h(["uint8"], [6]),
    }


def test_vault_state_reads_asset_and_totals():
    client, requests = make_client(vault_responses())
    state = get_vault_state(client, VAULT, block=123)
    assert state.asset.lower() == ASSET
    assert state.total_assets == 2_000_000
    assert state.total_supply == 1_000_000
    assert state.decimals == 6
    assert state.address.lower() == VAULT
    assert all(req["params"][1] == "0x7b" for req in requests)
    assert state.to_dict()["total_assets"] == 2_000_000


def test_conversion_and_preview_calls_encode_amounts():
    def echo_assets(data):
        (amount,) = decode_call("convertToShares(uint256)", data)
        return h(["uint256"], [amount // 2])

    def echo_shares(data):
        (amount,) = decode_call("convertToAssets(uint256)", data)
        return h(["uint256"], [amount * 2])

    def preview_dep(data):
        (amount,) = decode_call("previewDeposit(uint256)", data)
        return h(["uint256"], [amount // 2])

    def preview_red(data):
        (amount,) = decode_call("previewRedeem(uint256)", data)
        return h(["uint256"], [amount * 2 - 1])

    def max_dep(data):
        (receiver,) = decode_call("maxDeposit(address)", data)
        assert receiver.lower() == RECEIVER
        return h(["uint256"], [5_000])

    client, _ = make_client(
        {
            "convertToShares(uint256)": echo_assets,
            "convertToAssets(uint256)": echo_shares,
            "previewDeposit(uint256)": preview_dep,
            "previewRedeem(uint256)": preview_red,
            "maxDeposit(address)": max_dep,
        }
    )
    assert convert_to_shares(client, VAULT, 100) == 50
    assert convert_to_assets(client, VAULT, 50) == 100
    assert preview_deposit(client, VAULT, 100) == 50
    assert preview_redeem(client, VAULT, 50) == 99
    assert max_deposit(client, VAULT, RECEIVER) == 5_000


def test_offline_share_math_uses_virtual_offset():
    # Empty vault with offset 0: 1 asset mints 1 share.
    assert preview_shares_offline(1, 0, 0) == 1
    assert preview_assets_offline(1, 0, 0) == 1
    # 100 assets into a vault with 200 assets and 100 shares.
    assert preview_shares_offline(100, 200, 100) == 100 * 101 // 201
    assert preview_assets_offline(50, 200, 100) == 50 * 201 // 101
    # Offset of 6 adds 10**6 virtual shares.
    assert preview_shares_offline(10, 0, 0, 6) == 10 * 10**6


def test_rejects_invalid_amounts_and_empty_responses():
    client, _ = make_client({"convertToShares(uint256)": "0x"})
    with pytest.raises(ValueError):
        convert_to_shares(client, VAULT, -1)
    with pytest.raises(ValueError):
        convert_to_shares(client, VAULT, True)
    with pytest.raises(RpcError, match="invalid convertToShares"):
        convert_to_shares(client, VAULT, 1)
    with pytest.raises(ValueError):
        preview_shares_offline(1, 0, 0, 19)
    with pytest.raises(ValueError):
        get_vault_state(client, "not-an-address")
