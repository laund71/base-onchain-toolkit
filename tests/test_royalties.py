import json

import pytest

from base_toolkit.codec import decode_call, encode, function_selector
from base_toolkit.royalties import ERC2981_INTERFACE_ID, get_royalty_info, supports_erc2981
from base_toolkit.rpc import RpcClient, RpcError

CONTRACT = "0x" + "11" * 20
RECEIVER = "0x" + "ab" * 20


def h(types, values) -> str:
    return "0x" + encode(types, values).hex()


def make_client(handler):
    def transport(url, payload, timeout):
        request = json.loads(payload)
        assert request["method"] == "eth_call"
        assert request["params"][0]["to"].lower() == CONTRACT
        result = handler(request["params"][0]["data"])
        body = {"jsonrpc": "2.0", "id": request["id"]}
        if result is None:
            body["error"] = {"message": "execution reverted"}
        else:
            body["result"] = result
        return json.dumps(body).encode()

    return RpcClient("base", rpc_urls=["https://example.invalid"], transport=transport)


def test_royalty_info_and_basis_points():
    def handler(data):
        if data.startswith(function_selector("royaltyInfo(uint256,uint256)")):
            token_id, sale_price = decode_call("royaltyInfo(uint256,uint256)", data)
            assert token_id == 7
            assert sale_price == 10_000
            return h(["address", "uint256"], [RECEIVER, 250])
        return None

    info = get_royalty_info(make_client(handler), CONTRACT, 7, 10_000)
    assert info.receiver.lower() == RECEIVER
    assert info.royalty_amount == 250
    assert info.royalty_bps == 250
    assert info.to_dict()["token_id"] == 7


def test_zero_sale_price_has_no_basis_points():
    def handler(data):
        token_id, sale_price = decode_call("royaltyInfo(uint256,uint256)", data)
        assert sale_price == 0
        return h(["address", "uint256"], [RECEIVER, 0])

    info = get_royalty_info(make_client(handler), CONTRACT, 1, 0)
    assert info.royalty_bps is None


def test_supports_erc2981_interface():
    def handler(data):
        if data.startswith(function_selector("supportsInterface(bytes4)")):
            (interface_id,) = decode_call("supportsInterface(bytes4)", data)
            return h(["bool"], [interface_id == bytes.fromhex(ERC2981_INTERFACE_ID[2:])])
        return None

    assert supports_erc2981(make_client(handler), CONTRACT) is True


def test_rejects_bad_inputs_and_reverts():
    client = make_client(lambda data: None)
    with pytest.raises(ValueError):
        get_royalty_info(client, CONTRACT, -1, 100)
    with pytest.raises(ValueError):
        get_royalty_info(client, CONTRACT, 1, -5)
    with pytest.raises(ValueError):
        get_royalty_info(client, "bad", 1, 100)
    with pytest.raises(RpcError, match="royaltyInfo"):
        get_royalty_info(client, CONTRACT, 1, 100)
