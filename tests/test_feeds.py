import json

import pytest

from base_toolkit.codec import encode, function_selector
from base_toolkit.feeds import get_price_feed, is_stale
from base_toolkit.rpc import RpcClient, RpcError

FEED = "0x" + "22" * 20


def h(types, values) -> str:
    return "0x" + encode(types, values).hex()


def make_client(responses):
    indexed = {function_selector(signature): response for signature, response in responses.items()}

    def transport(url, payload, timeout):
        request = json.loads(payload)
        assert request["method"] == "eth_call"
        selector = request["params"][0]["data"][:10]
        if selector not in indexed:
            body = {"jsonrpc": "2.0", "id": request["id"], "error": {"message": "execution reverted"}}
        else:
            body = {"jsonrpc": "2.0", "id": request["id"], "result": indexed[selector]}
        return json.dumps(body).encode()

    return RpcClient("base", rpc_urls=["https://example.invalid"], transport=transport)


def sample(**overrides):
    data = {
        "description()": h(["string"], ["ETH / USD"]),
        "decimals()": h(["uint8"], [8]),
        "version()": h(["uint256"], [4]),
        "latestRoundData()": h(
            ["uint80", "int256", "uint256", "uint256", "uint80"],
            [100, 3500_00000000, 1_700_000_000, 1_700_000_100, 100],
        ),
    }
    data.update(overrides)
    return data


def test_reads_latest_round_and_formats_price():
    feed = get_price_feed(make_client(sample()), FEED)
    assert feed.description == "ETH / USD"
    assert feed.decimals == 8
    assert feed.version == 4
    assert feed.round_id == 100
    assert feed.answer == 3500_00000000
    assert feed.formatted_answer == "3500"
    assert feed.round_complete is True
    assert feed.updated_at == 1_700_000_100
    assert is_stale(feed, now=1_700_000_200, max_age_seconds=3600) is False
    assert is_stale(feed, now=1_700_010_000, max_age_seconds=3600) is True


def test_negative_answer_and_incomplete_round_are_stale():
    negative = get_price_feed(
        make_client(
            sample(
                **{
                    "latestRoundData()": h(
                        ["uint80", "int256", "uint256", "uint256", "uint80"],
                        [7, -125_000000, 10, 20, 7],
                    )
                }
            )
        ),
        FEED,
    )
    assert negative.answer == -125_000000
    assert negative.formatted_answer == "-1.25"
    assert negative.round_complete is False
    assert is_stale(negative, now=30, max_age_seconds=100) is True

    incomplete = get_price_feed(
        make_client(
            sample(
                **{
                    "latestRoundData()": h(
                        ["uint80", "int256", "uint256", "uint256", "uint80"],
                        [9, 100, 10, 0, 8],
                    )
                }
            )
        ),
        FEED,
    )
    assert incomplete.round_complete is False
    assert is_stale(incomplete, now=50, max_age_seconds=1000) is True


def test_rejects_bad_feed_address_and_empty_round():
    with pytest.raises(ValueError):
        get_price_feed(make_client(sample()), "bad")
    client = make_client(sample(**{"latestRoundData()": "0x"}))
    with pytest.raises(RpcError, match="invalid latestRoundData"):
        get_price_feed(client, FEED)
    feed = get_price_feed(make_client(sample()), FEED)
    with pytest.raises(ValueError):
        is_stale(feed, now=-1, max_age_seconds=1)
