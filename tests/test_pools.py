import json
from fractions import Fraction

import pytest

from base_toolkit.codec import encode, function_selector
from base_toolkit.pools import format_price, get_v3_pool_state, price_from_sqrt_price_x96
from base_toolkit.rpc import RpcClient, RpcError

POOL = "0x" + "11" * 20
TOKEN0 = "0x" + "aa" * 20
TOKEN1 = "0x" + "bb" * 20


def h(types, values) -> str:
    return "0x" + encode(types, values).hex()


def make_client(handler):
    def transport(url, payload, timeout):
        request = json.loads(payload)
        assert request["method"] == "eth_call"
        assert request["params"][0]["to"].lower() == POOL
        result = handler(request["params"][0]["data"])
        body = {"jsonrpc": "2.0", "id": request["id"]}
        if result is None:
            body["error"] = {"message": "execution reverted"}
        else:
            body["result"] = result
        return json.dumps(body).encode()

    return RpcClient("base", rpc_urls=["https://example.invalid"], transport=transport)


def pool_handler(data):
    responses = {
        function_selector("token0()"): h(["address"], [TOKEN0]),
        function_selector("token1()"): h(["address"], [TOKEN1]),
        function_selector("fee()"): h(["uint24"], [3000]),
        function_selector("tickSpacing()"): h(["int24"], [60]),
        function_selector("liquidity()"): h(["uint128"], [123456]),
        function_selector("slot0()"): h(
            ["uint160", "int24", "uint16", "uint16", "uint16", "uint8", "bool"],
            [2**96, -12, 1, 2, 3, 0, True],
        ),
    }
    return responses.get(data[:10])


def test_price_is_one_when_sqrt_price_is_q96():
    assert price_from_sqrt_price_x96(2**96) == Fraction(1, 1)
    assert price_from_sqrt_price_x96(2 * 2**96) == Fraction(4, 1)
    assert format_price(Fraction(1, 2), 4) == "0.5000"
    assert format_price(Fraction(5, 2), 0) == "2"


def test_pool_state_reads_slot0_and_negative_tick():
    state = get_v3_pool_state(make_client(pool_handler), POOL)
    assert state.token0.lower() == TOKEN0
    assert state.token1.lower() == TOKEN1
    assert state.fee == 3000
    assert state.tick_spacing == 60
    assert state.liquidity == 123456
    assert state.tick == -12
    assert state.unlocked is True
    assert state.price_token1_per_token0 == Fraction(1, 1)
    assert state.to_dict()["price_token1_per_token0"] == "1.000000000000000000"


def test_rejects_bad_sqrt_price_and_reverts():
    with pytest.raises(ValueError):
        price_from_sqrt_price_x96(-1)
    with pytest.raises(ValueError):
        price_from_sqrt_price_x96(2**160)
    with pytest.raises(ValueError):
        format_price(Fraction(1, 1), 40)
    client = make_client(lambda data: None)
    with pytest.raises(RpcError, match="token0"):
        get_v3_pool_state(client, POOL)
    with pytest.raises(ValueError):
        get_v3_pool_state(client, "bad")
