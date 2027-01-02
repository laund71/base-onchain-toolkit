import base64
import json

import pytest

from base_toolkit.basename_records import decode_contenthash, evm_coin_type, get_basename_records
from base_toolkit.basenames import REGISTRIES, namehash
from base_toolkit.codec import decode_call, encode, function_selector
from base_toolkit.rpc import RpcClient, RpcError

RESOLVER = "0x" + "22" * 20
OWNER = "0x" + "ab" * 20
NODE = namehash("alice.base.eth")
IPFS = bytes.fromhex("e30101701220") + bytes.fromhex("29f2d17be6139079dc48696d1f582a8530eb9805b561eda517e22a892c7e3f1f")


def h(types, values):
    return "0x" + encode(types, values).hex()


def make_client(resolver=RESOLVER, content=IPFS, coin=None, network="base"):
    calls = []

    def transport(url, payload, timeout):
        req = json.loads(payload)
        assert req["method"] == "eth_call"
        target = req["params"][0]["to"].lower()
        data, block = req["params"][0]["data"], req["params"][1]
        calls.append((target, data, block))
        selector = data[:10]
        if selector == function_selector("resolver(bytes32)"):
            assert target == REGISTRIES[8453 if network == "base" else 84532]
            assert decode_call("resolver(bytes32)", data) == (NODE,)
            result = h(["address"], [resolver])
        else:
            assert target == RESOLVER
            if selector == function_selector("text(bytes32,string)"):
                node, key = decode_call("text(bytes32,string)", data)
                assert node == NODE
                result = h(["string"], ["https://example.com" if key == "url" else ""])
            elif selector == function_selector("contenthash(bytes32)"):
                result = h(["bytes"], [content])
            elif selector == function_selector("addr(bytes32,uint256)"):
                _, coin_type = decode_call("addr(bytes32,uint256)", data)
                value = coin if coin is not None else (b"\x01\x02" if coin_type == 501 else bytes.fromhex(OWNER[2:]))
                result = h(["bytes"], [value])
            else:
                raise AssertionError(data)
        return json.dumps({"jsonrpc": "2.0", "id": req["id"], "result": result}).encode()

    return RpcClient(network, rpc_urls=["https://example.invalid"], transport=transport), calls

def test_read_selected_records():
    client, calls = make_client()
    base_coin = evm_coin_type(8453)
    result = get_basename_records(
        client, " Alice.Base.Eth ", ["url", "avatar", "url"], [base_coin, 501], content=True, block=123
    )
    assert result.name == "alice.base.eth"
    assert result.resolver == RESOLVER
    assert result.text == {"url": "https://example.com", "avatar": None}
    assert result.addresses[str(base_coin)].lower() == OWNER
    assert result.addresses["501"] == "0x0102"
    assert result.contenthash["protocol"] == "ipfs"
    assert len(calls) == 6
    assert {block for _, _, block in calls} == {"0x7b"}
    json.dumps(result.to_dict())


def test_missing_resolver_and_sepolia():
    client, calls = make_client(resolver="0x" + "00" * 20, network="base-sepolia")
    result = get_basename_records(client, "alice.base.eth", ["url"], [60], content=True)
    assert result.resolver is None
    assert result.text == {"url": None}
    assert result.addresses == {"60": None}
    assert result.contenthash is None
    assert len(calls) == 1


def test_contenthash_decoding():
    result = decode_contenthash(IPFS)
    assert result["digest"] == "0x" + IPFS[6:].hex()
    uri = result["uri"]
    assert uri.startswith("ipfs://b")
    encoded = uri[len("ipfs://b"):].upper()
    decoded = base64.b32decode(encoded + "=" * ((-len(encoded)) % 8))
    assert decoded == IPFS[2:]
    swarm = bytes.fromhex("e40101fa011b20") + bytes([0x33]) * 32
    assert decode_contenthash(swarm)["uri"] == "bzz://" + "33" * 32
    assert decode_contenthash(b"") is None
    assert decode_contenthash(b"\x01abc")["uri"] is None


@pytest.mark.parametrize("data", [
    b"\x80",
    b"\xe3\x81\x00",
    IPFS[:-1],
    IPFS + b"\x00",
    bytes.fromhex("e30100") + IPFS[3:],
    b"\xff" * 10,
])
def test_malformed_contenthash(data):
    with pytest.raises(ValueError):
        decode_contenthash(data)


def test_invalid_inputs_and_responses():
    client, calls = make_client()
    for kwargs in [{"keys": "url"}, {"keys": [""]}, {"coin_types": [-1]}, {"coin_types": [True]}]:
        with pytest.raises(ValueError):
            get_basename_records(client, "alice.base.eth", **kwargs)
    assert calls == []
    client, _ = make_client(coin=b"\x01")
    with pytest.raises(RpcError, match="invalid EVM address"):
        get_basename_records(client, "alice.base.eth", coin_types=[60])
    client, _ = make_client(content=b"\xe3")
    with pytest.raises(RpcError, match="invalid contenthash"):
        get_basename_records(client, "alice.base.eth", content=True)
    client, _ = make_client(coin=b"", content=b"")
    result = get_basename_records(client, "alice.base.eth", coin_types=[60], content=True)
    assert result.addresses == {"60": None}
    assert result.contenthash is None


def test_coin_types():
    assert evm_coin_type(1) == 60
    assert evm_coin_type(8453) == 0x80000000 + 8453
    with pytest.raises(ValueError):
        evm_coin_type(0)
