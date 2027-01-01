import json

import pytest

from base_toolkit.codec import decode_call, encode, function_selector
from base_toolkit.erc1271 import (
    ERC1271_INVALID_VALUE,
    ERC1271_MAGIC_VALUE,
    check_contract_signature,
)
from base_toolkit.rpc import RpcClient, RpcError

CONTRACT = "0x" + "11" * 20
DIGEST = "0x" + "ab" * 32
SIGNATURE = "0x" + "cd" * 65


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


def test_magic_value_is_valid():
    def handler(data):
        if not data.startswith(function_selector("isValidSignature(bytes32,bytes)")):
            return None
        digest, signature = decode_call("isValidSignature(bytes32,bytes)", data)
        assert digest == bytes.fromhex(DIGEST[2:])
        assert signature == bytes.fromhex(SIGNATURE[2:])
        return h(["bytes4"], [bytes.fromhex(ERC1271_MAGIC_VALUE[2:])])

    result = check_contract_signature(make_client(handler), CONTRACT, DIGEST, SIGNATURE)
    assert result.valid is True
    assert result.magic_value == ERC1271_MAGIC_VALUE
    assert result.digest == DIGEST


def test_other_magic_value_is_invalid():
    def handler(data):
        return h(["bytes4"], [bytes.fromhex(ERC1271_INVALID_VALUE[2:])])

    result = check_contract_signature(make_client(handler), CONTRACT, bytes.fromhex(DIGEST[2:]), b"")
    assert result.valid is False
    assert result.magic_value == ERC1271_INVALID_VALUE


def test_rejects_bad_hash_signature_and_reverts():
    client = make_client(lambda data: None)
    with pytest.raises(ValueError, match="32 bytes"):
        check_contract_signature(client, CONTRACT, "0x1234", SIGNATURE)
    with pytest.raises(ValueError, match="whole bytes"):
        check_contract_signature(client, CONTRACT, DIGEST, "0xabc")
    with pytest.raises(RpcError, match="isValidSignature"):
        check_contract_signature(client, CONTRACT, DIGEST, SIGNATURE)
