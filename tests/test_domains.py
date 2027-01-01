import json

import pytest

from base_toolkit.codec import encode, function_selector
from base_toolkit.domains import decode_domain_fields, get_eip712_domain
from base_toolkit.rpc import RpcClient, RpcError

CONTRACT = "0x" + "11" * 20
VERIFYING = "0x" + "22" * 20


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


def test_decode_domain_fields_bitmask():
    present = decode_domain_fields(b"\x0f")
    assert present == {
        "name": True,
        "version": True,
        "chain_id": True,
        "verifying_contract": True,
        "salt": False,
    }
    assert decode_domain_fields("0x1f")["salt"] is True
    assert decode_domain_fields(0x01)["name"] is True
    with pytest.raises(ValueError):
        decode_domain_fields(b"\x01\x02")
    with pytest.raises(ValueError):
        decode_domain_fields(256)


def test_reads_eip712_domain():
    def handler(data):
        if data.startswith(function_selector("eip712Domain()")):
            return h(
                ["bytes1", "string", "string", "uint256", "address", "bytes32", "uint256[]"],
                [b"\x0f", "USD Coin", "2", 8453, VERIFYING, bytes(32), []],
            )
        return None

    domain = get_eip712_domain(make_client(handler), CONTRACT)
    assert domain.name == "USD Coin"
    assert domain.version == "2"
    assert domain.chain_id == 8453
    assert domain.verifying_contract.lower() == VERIFYING
    assert domain.fields == "0x0f"
    assert domain.present["salt"] is False
    assert domain.extensions == ()
    assert domain.to_dict()["chain_id"] == 8453


def test_reverted_domain_raises():
    client = make_client(lambda data: None)
    with pytest.raises(RpcError, match="eip712Domain"):
        get_eip712_domain(client, CONTRACT)
    with pytest.raises(ValueError):
        get_eip712_domain(client, "bad")
