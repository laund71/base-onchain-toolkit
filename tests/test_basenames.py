import json

import pytest

from base_toolkit.basenames import (
    chain_coin_type,
    namehash,
    resolve_basename,
    reverse_basename,
    reverse_node,
)
from base_toolkit.keccak import keccak256
from base_toolkit.rpc import RpcClient

OWNER = "0x5810557e386229a169c330e99a032952f468dc49"
RESOLVER = "0xc6d566a56a1aff6508b41f6c90ff131615583bcd"


def word_address(address: str) -> str:
    return "0x" + address[2:].lower().rjust(64, "0")


def dynamic_string(text: str) -> str:
    raw = text.encode()
    return "0x" + format(32, "064x") + format(len(raw), "064x") + raw.hex().ljust(64, "0")


class ScriptedTransport:
    def __init__(self, handler):
        self.handler = handler
        self.calls = []

    def __call__(self, url, payload, timeout):
        body = json.loads(payload.decode())
        self.calls.append(body)
        result = self.handler(body)
        return json.dumps({"jsonrpc": "2.0", "id": body["id"], "result": result}).encode()


def test_namehash_empty_and_eth():
    assert namehash("") == b"\x00" * 32
    # ENS namehash("eth") = keccak256(0x00..00 + keccak256("eth"))
    expected = keccak256(b"\x00" * 32 + keccak256(b"eth"))
    assert namehash("eth") == expected
    assert namehash("ETH") == expected


def test_namehash_rejects_empty_label():
    with pytest.raises(ValueError):
        namehash("alice..base.eth")


def test_base_coin_type():
    assert chain_coin_type(8453) == "80002105"
    assert chain_coin_type(84532) == "80014A34"
    assert chain_coin_type(1) == "addr"


def test_reverse_node_is_32_bytes_and_address_specific():
    node = reverse_node(OWNER, 8453)
    assert len(node) == 32
    other = reverse_node("0x4200000000000000000000000000000000000006", 8453)
    assert node != other
    assert reverse_node(OWNER.upper().replace("0X", "0x"), 8453) == node


def test_resolve_basename_reads_registry_then_resolver():
    node = namehash("alice.base.eth")

    def handler(body):
        assert body["method"] == "eth_call"
        to = body["params"][0]["to"].lower()
        data = body["params"][0]["data"]
        assert data.endswith(node.hex())
        if to == "0xb94704422c2a1e396835a571837aa5ae53285a95":
            assert data.startswith("0x0178b8bf")
            return word_address(RESOLVER)
        assert to == RESOLVER
        assert data.startswith("0x3b3b57de")
        return word_address(OWNER)

    client = RpcClient("base", rpc_urls=("https://example.invalid",), transport=ScriptedTransport(handler))
    result = resolve_basename(client, "Alice.base.eth")
    assert result.name == "alice.base.eth"
    assert result.resolver == RESOLVER
    assert result.address == OWNER


def test_resolve_basename_without_resolver():
    def handler(body):
        return word_address("0x" + "00" * 20)

    client = RpcClient("base", rpc_urls=("https://example.invalid",), transport=ScriptedTransport(handler))
    result = resolve_basename(client, "missing.base.eth")
    assert result.resolver is None
    assert result.address is None


def test_reverse_basename_decodes_name():
    def handler(body):
        to = body["params"][0]["to"].lower()
        data = body["params"][0]["data"]
        assert to == RESOLVER
        assert data.startswith("0x691f3431")
        return dynamic_string("alice.base.eth")

    client = RpcClient("base", rpc_urls=("https://example.invalid",), transport=ScriptedTransport(handler))
    assert reverse_basename(client, OWNER) == "alice.base.eth"


def test_reverse_basename_empty():
    client = RpcClient(
        "base",
        rpc_urls=("https://example.invalid",),
        transport=ScriptedTransport(lambda body: "0x"),
    )
    assert reverse_basename(client, OWNER) is None
