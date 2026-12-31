import json

import pytest

from base_toolkit.codec import encode, function_selector
from base_toolkit.l1block import L1_BLOCK, get_l1_block_attributes
from base_toolkit.rpc import RpcClient, RpcError

BLOCK_HASH = bytes.fromhex("ab" * 32)


def h(types, values) -> str:
    return "0x" + encode(types, values).hex()


def make_client(responses, seen=None):
    indexed = {function_selector(signature): response for signature, response in responses.items()}

    def transport(url, payload, timeout):
        request = json.loads(payload)
        assert request["method"] == "eth_call"
        assert request["params"][0]["to"].lower() == L1_BLOCK.lower()
        if seen is not None:
            seen.append(request["params"][1])
        selector = request["params"][0]["data"][:10]
        if selector not in indexed:
            body = {"jsonrpc": "2.0", "id": request["id"], "error": {"message": "execution reverted"}}
        else:
            body = {"jsonrpc": "2.0", "id": request["id"], "result": indexed[selector]}
        return json.dumps(body).encode()

    return RpcClient("base", rpc_urls=["https://example.invalid"], transport=transport)


def core():
    return {
        "number()": h(["uint64"], [21_000_000]),
        "timestamp()": h(["uint64"], [1_700_000_000]),
        "basefee()": h(["uint256"], [12_000_000_000]),
        "hash()": h(["bytes32"], [BLOCK_HASH]),
        "sequenceNumber()": h(["uint64"], [42]),
    }


def test_reads_core_and_optional_ecotone_fields():
    seen = []
    responses = core()
    responses.update(
        {
            "blobBaseFee()": h(["uint256"], [1]),
            "baseFeeScalar()": h(["uint32"], [5227]),
            "blobBaseFeeScalar()": h(["uint32"], [1014213]),
        }
    )
    attrs = get_l1_block_attributes(make_client(responses, seen), block=99)
    assert attrs.number == 21_000_000
    assert attrs.timestamp == 1_700_000_000
    assert attrs.basefee == 12_000_000_000
    assert attrs.block_hash == "0x" + "ab" * 32
    assert attrs.sequence_number == 42
    assert attrs.blob_basefee == 1
    assert attrs.base_fee_scalar == 5227
    assert attrs.blob_base_fee_scalar == 1014213
    assert set(seen) == {"0x63"}


def test_missing_optional_getters_are_none():
    attrs = get_l1_block_attributes(make_client(core()))
    assert attrs.blob_basefee is None
    assert attrs.base_fee_scalar is None
    assert attrs.blob_base_fee_scalar is None
    assert attrs.to_dict()["sequence_number"] == 42


def test_empty_core_response_raises():
    responses = core()
    responses["number()"] = "0x"
    with pytest.raises(RpcError, match="invalid L1Block number"):
        get_l1_block_attributes(make_client(responses))
