import json

import pytest

from base_toolkit.contracts import (
    ADMIN_SLOT,
    BEACON_SLOT,
    IMPLEMENTATION_SLOT,
    create2_address,
    create_address,
    get_storage,
    inspect_contract,
)
from base_toolkit.codec import encode
from base_toolkit.keccak import keccak256_hex
from base_toolkit.rpc import RpcClient, RpcError

PROXY = "0x" + "11" * 20
IMPL = "0x" + "22" * 20
ADMIN = "0x" + "33" * 20
BEACON = "0x" + "44" * 20
ZERO = "0x" + "00" * 20


def make_client(code="0x6000", slots=None):
    calls = []
    slots = slots or {}

    def transport(url, payload, timeout):
        request = json.loads(payload)
        method, params = request["method"], request["params"]
        calls.append(request)
        assert method == "eth_blockNumber" or params[-1] == "0xa"
        if method == "eth_blockNumber":
            result = "0xa"
        elif method == "eth_getCode":
            result = code if params[0].lower() == PROXY else "0x60016002"
        elif method == "eth_getStorageAt":
            assert params[0].lower() == PROXY
            value = slots.get(params[1])
            result = "0x" + ("00" * 12 + value[2:] if value else "00" * 32)
        elif method == "eth_call":
            assert params[0]["to"].lower() == BEACON
            assert params[0]["data"] == "0x5c60da1b"
            result = "0x" + encode(["address"], [IMPL]).hex()
        else:
            raise AssertionError(method)
        return json.dumps({"jsonrpc": "2.0", "id": request["id"], "result": result}).encode()

    return RpcClient(transport=transport), calls


@pytest.mark.parametrize(
    "sender,nonce,expected",
    [
        ("0x1a1e021a302c237453d3d45c7b82b19ceeb7e2e6", 0, "0xFBA3912Ca04dd458c843e2EE08967fC04f3579c2"),
        ("0xc961145a54C96E3aE9bAA048c4F4D6b04C13916b", 5, "0x30b3F7E5B61d6343Af9B4f98Ed92c003d8fc600F"),
        ("0xc961145a54C96E3aE9bAA048c4F4D6b04C13916b", 69420, "0xDf2e056f7062790dF95A472f691670717Ae7b1B6"),
    ],
)
def test_create_vectors(sender, nonce, expected):
    assert create_address(sender, nonce) == expected


@pytest.mark.parametrize(
    "sender,salt,expected",
    [
        (ZERO, "0x" + "00" * 32, "0x4D1A2e2bB4F88F0250f26Ffff098B0b30B26BF38"),
        ("0xdeadbeef00000000000000000000000000000000", "0x" + "00" * 32, "0xB928f69Bb1D91Cd65274e3c79d8986362984fDA3"),
        (
            "0xdeadbeef00000000000000000000000000000000",
            "0x000000000000000000000000feed000000000000000000000000000000000000",
            "0xD04116cDd17beBE565EB2422F2497E06cC1C9833",
        ),
    ],
)
def test_create2_vectors(sender, salt, expected):
    assert create2_address(sender, salt, "0x00") == expected


def test_eip1967_slot_values():
    assert IMPLEMENTATION_SLOT == "0x360894a13ba1a3210667c828492db98dca3e2076cc3735a920a3ca505d382bbc"
    assert ADMIN_SLOT == "0xb53127684a568b3173ae13b9f8a6016e243e63b6e8ee1178d6a717850b5d6103"
    assert BEACON_SLOT == "0xa3f0ad74e5423aebfd80d3ef4346578335a9a72aeaee59ff6cb3582b35133d50"


def test_implementation_proxy():
    client, _ = make_client(slots={IMPLEMENTATION_SLOT: IMPL, ADMIN_SLOT: ADMIN})
    info = inspect_contract(client, PROXY)
    assert info.proxy_type == "eip1967"
    assert info.implementation.lower() == IMPL
    assert info.admin.lower() == ADMIN
    assert info.block == "0xa"
    assert info.implementation_code_size == 4
    assert info.code_hash == keccak256_hex(bytes.fromhex("6000"))


def test_beacon_proxy():
    client, _ = make_client(slots={BEACON_SLOT: BEACON})
    info = inspect_contract(client, PROXY, 10)
    assert info.proxy_type == "eip1967-beacon"
    assert info.beacon.lower() == BEACON
    assert info.implementation.lower() == IMPL


@pytest.mark.parametrize(
    "code,kind",
    [
        ("0x363d3d373d3d3d363d73" + IMPL[2:] + "5af43d82803e903d91602b57fd5bf3", "eip1167"),
        ("0xef0100" + IMPL[2:], "eip7702"),
    ],
)
def test_code_based_delegation(code, kind):
    client, calls = make_client(code=code)
    info = inspect_contract(client, PROXY, 10)
    assert info.proxy_type == kind
    assert info.implementation.lower() == IMPL
    assert all(call["method"] != "eth_getStorageAt" for call in calls)


def test_plain_contract_and_empty_account():
    client, _ = make_client()
    assert inspect_contract(client, PROXY, 10).proxy_type is None
    client, calls = make_client(code="0x")
    info = inspect_contract(client, PROXY, 10)
    assert info.code_size == 0 and info.proxy_type is None
    assert len(calls) == 1


def test_invalid_inputs_and_conflicting_slots():
    client, calls = make_client()
    with pytest.raises(ValueError):
        create_address(PROXY, -1)
    with pytest.raises(ValueError):
        create2_address(PROXY, b"short", b"")
    with pytest.raises(ValueError):
        get_storage(client, PROXY, -1)
    assert calls == []
    client, _ = make_client(slots={IMPLEMENTATION_SLOT: IMPL, BEACON_SLOT: BEACON})
    with pytest.raises(RpcError):
        inspect_contract(client, PROXY, 10)
