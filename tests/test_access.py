import json

import pytest

from base_toolkit.access import DEFAULT_ADMIN_ROLE, get_owner, get_role_admin, has_role, role_id
from base_toolkit.codec import decode_call, encode, function_selector
from base_toolkit.keccak import keccak256
from base_toolkit.rpc import RpcClient, RpcError

CONTRACT = "0x" + "11" * 20
OWNER = "0x" + "ab" * 20
ACCOUNT = "0x" + "cd" * 20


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


def test_role_id_hashes_names_and_keeps_ids():
    assert role_id("MINTER_ROLE") == "0x" + keccak256(b"MINTER_ROLE").hex()
    raw = "0x" + "11" * 32
    assert role_id(raw) == raw
    assert role_id(DEFAULT_ADMIN_ROLE) == DEFAULT_ADMIN_ROLE
    with pytest.raises(ValueError):
        role_id("")
    with pytest.raises(ValueError):
        role_id("0x1234")


def test_owner_and_role_reads():
    minter = bytes.fromhex(role_id("MINTER_ROLE")[2:])

    def handler(data):
        if data.startswith(function_selector("owner()")):
            return h(["address"], [OWNER])
        if data.startswith(function_selector("hasRole(bytes32,address)")):
            role, account = decode_call("hasRole(bytes32,address)", data)
            assert account.lower() == ACCOUNT
            return h(["bool"], [role == minter])
        if data.startswith(function_selector("getRoleAdmin(bytes32)")):
            (role,) = decode_call("getRoleAdmin(bytes32)", data)
            assert role == minter
            return h(["bytes32"], [bytes(32)])
        return None

    client = make_client(handler)
    assert get_owner(client, CONTRACT).lower() == OWNER
    assert has_role(client, CONTRACT, "MINTER_ROLE", ACCOUNT) is True
    assert has_role(client, CONTRACT, "BURNER_ROLE", ACCOUNT) is False
    assert get_role_admin(client, CONTRACT, "MINTER_ROLE") == DEFAULT_ADMIN_ROLE


def test_reverted_owner_raises():
    client = make_client(lambda data: None)
    with pytest.raises(RpcError, match="owner"):
        get_owner(client, CONTRACT)
    with pytest.raises(ValueError):
        get_owner(client, "bad")
