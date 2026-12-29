import json

import pytest

from base_toolkit.fee_history import check_chain, get_fee_history
from base_toolkit.rpc import RpcClient, RpcError


def history(**changes):
    result = {
        "oldestBlock": "0x64",
        "baseFeePerGas": ["0x64", "0x78", "0x96"],
        "gasUsedRatio": [0.25, 0.75],
        "reward": [["0x1", "0x2", "0x4"], ["0x3", "0x4", "0x9"]],
    }
    result.update(changes)
    return result


def make_client(result, network="base"):
    calls = []

    def transport(url, payload, timeout):
        request = json.loads(payload)
        calls.append(request)
        value = result[request["method"]] if request["method"] != "eth_feeHistory" else result
        return json.dumps({"jsonrpc": "2.0", "id": request["id"], "result": value}).encode()

    return RpcClient(network, transport=transport), calls


def test_chain_check():
    client, _ = make_client({"eth_chainId": hex(8453), "web3_clientVersion": "test-node"})
    result = check_chain(client, include_client_version=True)
    assert result.matches
    assert result.client_version == "test-node"
    wrong, _ = make_client({"eth_chainId": hex(8453)}, network="base-sepolia")
    assert not check_chain(wrong, strict=False).matches
    with pytest.raises(RpcError, match="chain id mismatch"):
        check_chain(wrong)


def test_fee_history_and_suggestion():
    client, calls = make_client(history())
    result = get_fee_history(client, 2, 101)
    assert calls[0]["params"] == ["0x2", "0x65", [10, 50, 90]]
    assert result.oldest_block == 100
    assert result.base_fees == (100, 120, 150)
    assert result.next_base_fee == 150
    assert result.suggest_fees() == {"max_priority_fee_per_gas": 6, "max_fee_per_gas": 306}


def test_no_percentiles_and_short_history():
    data = history()
    del data["reward"]
    client, _ = make_client(data)
    result = get_fee_history(client, 10, reward_percentiles=[])
    assert result.rewards == ((), ())
    assert result.suggest_fees(1) == {"max_priority_fee_per_gas": 0, "max_fee_per_gas": 150}


@pytest.mark.parametrize(
    "changes",
    [
        {"baseFeePerGas": ["0x1"]},
        {"gasUsedRatio": []},
        {"gasUsedRatio": [-1, 0]},
        {"baseFeePerGas": ["bad", "0x1", "0x2"]},
        {"reward": [["0x1"], ["0x2"]]},
        {"reward": None},
    ],
)
def test_malformed_history(changes):
    client, _ = make_client(history(**changes))
    with pytest.raises(RpcError):
        get_fee_history(client, 2)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"block_count": 0},
        {"block_count": 1025},
        {"block_count": True},
        {"reward_percentiles": [50, 10]},
        {"reward_percentiles": [10, 10]},
        {"reward_percentiles": [101]},
        {"reward_percentiles": [float("nan")]},
        {"newest_block": "unknown"},
    ],
)
def test_invalid_requests(kwargs):
    client, calls = make_client(history())
    with pytest.raises(ValueError):
        get_fee_history(client, **kwargs)
    assert calls == []
