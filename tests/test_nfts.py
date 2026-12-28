import json

import pytest

from base_toolkit.nfts import (
    encode_owner_of,
    encode_token_uri,
    get_collection_name,
    get_nft_balance,
    get_nft_owner,
    get_token_uri,
)
from base_toolkit.rpc import RpcClient

CONTRACT = "0x4200000000000000000000000000000000000010"
OWNER = "0x5810557e386229a169c330e99a032952f468dc49"


def word(value: int) -> str:
    return "0x" + format(value, "064x")


def word_address(address: str) -> str:
    return "0x" + address[2:].lower().rjust(64, "0")


def dynamic_string(text: str) -> str:
    raw = text.encode()
    return "0x" + format(32, "064x") + format(len(raw), "064x") + raw.hex().ljust(((len(raw) + 31) // 32) * 64, "0")


class ScriptedTransport:
    def __init__(self, handler):
        self.handler = handler

    def __call__(self, url, payload, timeout):
        body = json.loads(payload.decode())
        result = self.handler(body)
        if isinstance(result, dict) and "error" in result:
            return json.dumps({"jsonrpc": "2.0", "id": body["id"], "error": result["error"]}).encode()
        return json.dumps({"jsonrpc": "2.0", "id": body["id"], "result": result}).encode()


def client_for(handler):
    return RpcClient("base", rpc_urls=("https://example.invalid",), transport=ScriptedTransport(handler))


def test_owner_of_encoding():
    encoded = encode_owner_of(7)
    assert encoded.startswith("0x6352211e")
    assert encoded.endswith(format(7, "064x"))
    assert encode_token_uri(7).startswith("0xc87b56dd")
    with pytest.raises(ValueError):
        encode_owner_of(-1)


def test_nft_balance():
    def handler(body):
        data = body["params"][0]["data"]
        assert data.startswith("0x70a08231")
        assert body["params"][0]["to"].lower() == CONTRACT
        return word(3)

    assert get_nft_balance(client_for(handler), CONTRACT, OWNER) == 3


def test_nft_owner():
    def handler(body):
        assert body["params"][0]["data"].startswith("0x6352211e")
        return word_address(OWNER)

    assert get_nft_owner(client_for(handler), CONTRACT, 1) == OWNER


def test_missing_token_revert_returns_none():
    def handler(body):
        return {"error": {"code": 3, "message": "execution reverted"}}

    assert get_nft_owner(client_for(handler), CONTRACT, 99) is None
    assert get_token_uri(client_for(handler), CONTRACT, 99) is None


def test_token_uri_and_collection_name():
    def handler(body):
        data = body["params"][0]["data"]
        if data.startswith("0xc87b56dd"):
            return dynamic_string("ipfs://example/1")
        assert data.startswith("0x06fdde03")
        return dynamic_string("Base Builder")

    client = client_for(handler)
    assert get_token_uri(client, CONTRACT, 1) == "ipfs://example/1"
    assert get_collection_name(client, CONTRACT) == "Base Builder"
