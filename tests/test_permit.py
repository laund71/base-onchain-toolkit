import json

import pytest

from base_toolkit.codec import decode_call, encode, function_selector
from base_toolkit.eip712 import hash_typed_data
from base_toolkit.permit import build_permit_typed_data, get_permit_nonce, hash_permit
from base_toolkit.rpc import RpcClient, RpcError

TOKEN = "0x" + "11" * 20
OWNER = "0x" + "22" * 20
SPENDER = "0x" + "33" * 20
DOMAIN = bytes.fromhex("44" * 32)


def h(types, values) -> str:
    return "0x" + encode(types, values).hex()


def make_client(nonce=7, domain=True):
    def transport(url, payload, timeout):
        request = json.loads(payload)
        assert request["method"] == "eth_call"
        data = request["params"][0]["data"]
        if data.startswith(function_selector("nonces(address)")):
            (owner,) = decode_call("nonces(address)", data)
            assert owner.lower() == OWNER
            result = h(["uint256"], [nonce])
        elif data.startswith(function_selector("DOMAIN_SEPARATOR()")) and domain:
            result = h(["bytes32"], [DOMAIN])
        else:
            return json.dumps(
                {"jsonrpc": "2.0", "id": request["id"], "error": {"message": "execution reverted"}}
            ).encode()
        return json.dumps({"jsonrpc": "2.0", "id": request["id"], "result": result}).encode()

    return RpcClient("base", rpc_urls=["https://example.invalid"], transport=transport)


def permit_kwargs(**overrides):
    data = dict(
        token_name="USD Coin",
        version="2",
        chain_id=8453,
        verifying_contract=TOKEN,
        owner=OWNER,
        spender=SPENDER,
        value=1_000_000,
        nonce=7,
        deadline=1_800_000_000,
    )
    data.update(overrides)
    return data


def test_permit_typed_data_hashes_stably():
    typed = build_permit_typed_data(**permit_kwargs())
    assert typed["primaryType"] == "Permit"
    assert typed["message"]["nonce"] == 7
    assert typed["domain"]["chainId"] == 8453
    digest = hash_permit(**permit_kwargs())
    assert digest == hash_typed_data(typed)
    assert len(digest) == 32
    assert hash_permit(**permit_kwargs(nonce=8)) != digest


def test_reads_nonce_and_domain_separator():
    record = get_permit_nonce(make_client(), TOKEN, OWNER)
    assert record.nonce == 7
    assert record.domain_separator == "0x" + "44" * 32
    missing = get_permit_nonce(make_client(domain=False), TOKEN, OWNER)
    assert missing.nonce == 7
    assert missing.domain_separator is None


def test_rejects_invalid_permit_fields():
    with pytest.raises(ValueError):
        build_permit_typed_data(**permit_kwargs(value=-1))
    with pytest.raises(ValueError):
        build_permit_typed_data(**permit_kwargs(chain_id=0))
    with pytest.raises(ValueError):
        build_permit_typed_data(**permit_kwargs(token_name=""))
    with pytest.raises(ValueError):
        get_permit_nonce(make_client(), "bad", OWNER)
