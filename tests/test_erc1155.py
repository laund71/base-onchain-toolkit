import json

import pytest

from base_toolkit.codec import decode_call, encode, function_selector
from base_toolkit.erc1155 import (
    ERC1155_INTERFACE,
    ERC1155_METADATA_INTERFACE,
    expand_erc1155_uri,
    get_multi_token_balance,
    get_multi_token_balances,
    get_multi_token_uri,
    is_approved_for_all,
    supports_interface,
)
from base_toolkit.keccak import keccak256
from base_toolkit.rpc import RpcClient, RpcError

CONTRACT = "0x" + "11" * 20
OWNER = "0x" + "22" * 20
OTHER = "0x" + "33" * 20


def make_client(responses):
    calls = []

    def transport(url, payload, timeout):
        request = json.loads(payload)
        calls.append(request)
        assert request["method"] == "eth_call"
        assert request["params"][0]["to"] == CONTRACT
        data = request["params"][0]["data"]
        output_type, value = responses[data[2:10]]
        return json.dumps({
            "jsonrpc": "2.0",
            "id": request["id"],
            "result": "0x" + encode([output_type], [value]).hex(),
        }).encode()

    return RpcClient(transport=transport), calls


def response(signature, output_type, value):
    return {function_selector(signature)[2:]: (output_type, value)}


def test_single_balance_at_historical_block():
    sig = "balanceOf(address,uint256)"
    client, calls = make_client(response(sig, "uint256", 7))
    assert get_multi_token_balance(client, CONTRACT, OWNER, 42, block="100") == 7
    assert decode_call(sig, calls[0]["params"][0]["data"]) == (OWNER, 42)
    assert calls[0]["params"][1] == "0x64"


def test_batch_balances():
    sig = "balanceOfBatch(address[],uint256[])"
    client, calls = make_client(response(sig, "uint256[]", [3, 0]))
    assert get_multi_token_balances(client, CONTRACT, OWNER, [1, 2]) == [3, 0]
    assert decode_call(sig, calls[0]["params"][0]["data"]) == ([OWNER, OWNER], [1, 2])
    assert get_multi_token_balances(client, CONTRACT, [OWNER, OTHER], [1, 2]) == [3, 0]
    assert decode_call(sig, calls[1]["params"][0]["data"]) == ([OWNER, OTHER], [1, 2])


def test_batch_validation():
    client, calls = make_client(response("balanceOfBatch(address[],uint256[])", "uint256[]", [1]))
    assert get_multi_token_balances(client, CONTRACT, OWNER, []) == []
    assert calls == []
    with pytest.raises(ValueError):
        get_multi_token_balances(client, CONTRACT, [OWNER], [1, 2])
    with pytest.raises(ValueError):
        get_multi_token_balance(client, CONTRACT, OWNER, -1)
    assert calls == []
    with pytest.raises(RpcError):
        get_multi_token_balances(client, CONTRACT, OWNER, [1, 2])


def test_uri_approval_and_interfaces():
    responses = {}
    responses.update(response("uri(uint256)", "string", "https://example.com/{id}.json"))
    responses.update(response("isApprovedForAll(address,address)", "bool", True))
    responses.update(response("supportsInterface(bytes4)", "bool", True))
    client, calls = make_client(responses)
    assert get_multi_token_uri(client, CONTRACT, 255) == "https://example.com/" + format(255, "064x") + ".json"
    assert is_approved_for_all(client, CONTRACT, OWNER, OTHER)
    assert supports_interface(client, CONTRACT, ERC1155_INTERFACE)
    assert decode_call("supportsInterface(bytes4)", calls[-1]["params"][0]["data"]) == (ERC1155_INTERFACE,)
    with pytest.raises(ValueError):
        supports_interface(client, CONTRACT, "0x1234")
    assert expand_erc1155_uri("ipfs://same", 1) == "ipfs://same"


def test_interface_ids_are_computed_from_functions():
    def interface(functions):
        result = 0
        for function in functions:
            result ^= int.from_bytes(keccak256(function.encode())[:4], "big")
        return result.to_bytes(4, "big")

    assert ERC1155_INTERFACE == interface([
        "balanceOf(address,uint256)",
        "balanceOfBatch(address[],uint256[])",
        "setApprovalForAll(address,bool)",
        "isApprovedForAll(address,address)",
        "safeTransferFrom(address,address,uint256,uint256,bytes)",
        "safeBatchTransferFrom(address,address,uint256[],uint256[],bytes)",
    ])
    assert ERC1155_METADATA_INTERFACE == interface(["uri(uint256)"])
