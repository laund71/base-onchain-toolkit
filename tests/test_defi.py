import json
import re

import pytest

from base_toolkit.checksum import to_checksum_address
from base_toolkit.codec import encode, function_selector
from base_toolkit.defi import get_pair_reserves, get_token_metadata
from base_toolkit.rpc import RpcClient, RpcError

CONTRACT = "0x" + "11" * 20
TOKEN0 = "0x" + "ab" * 20
TOKEN1 = "0x" + "cd" * 20


def h(types, values) -> str:
    return "0x" + encode(types, values).hex()


def token_responses() -> dict:
    return {
        "name()": h(["string"], ["USD Coin"]),
        "symbol()": h(["string"], ["USDC"]),
        "decimals()": h(["uint8"], [6]),
        "totalSupply()": h(["uint256"], [1_234_500_000]),
    }


def pair_responses() -> dict:
    return {
        "token0()": h(["address"], [TOKEN0]),
        "token1()": h(["address"], [TOKEN1]),
        "getReserves()": h(["uint112", "uint112", "uint32"], [1000, 2000, 1_700_000_000]),
    }


def make_client(responses):
    requests = []
    indexed = {function_selector(signature): response for signature, response in responses.items()}

    def transport(url, payload, timeout):
        request = json.loads(payload)
        requests.append(request)
        assert request["method"] == "eth_call"
        assert request["params"][0]["to"].lower() == CONTRACT
        response = indexed[request["params"][0]["data"]]
        body = {"jsonrpc": "2.0", "id": request["id"]}
        if isinstance(response, dict):
            body.update(response)
        else:
            body["result"] = response
        return json.dumps(body).encode()

    return RpcClient(transport=transport), requests


def test_token_metadata() -> None:
    client, requests = make_client(token_responses())
    metadata = get_token_metadata(client, CONTRACT, block=42)
    assert metadata.name == "USD Coin"
    assert metadata.symbol == "USDC"
    assert metadata.decimals == 6
    assert metadata.total_supply == 1_234_500_000
    assert metadata.formatted_total_supply == "1234.5"
    assert metadata.to_dict()["formatted_total_supply"] == "1234.5"
    assert metadata.address == to_checksum_address(CONTRACT)
    assert len(requests) == 4
    assert all(request["params"][1] == "0x2a" for request in requests)


def test_legacy_bytes32_metadata() -> None:
    responses = token_responses()
    responses["name()"] = "0x" + b"Maker".ljust(32, bytes(1)).hex()
    responses["symbol()"] = "0x" + b"MKR".ljust(32, bytes(1)).hex()
    client, _ = make_client(responses)
    metadata = get_token_metadata(client, CONTRACT)
    assert (metadata.name, metadata.symbol) == ("Maker", "MKR")


def test_unusually_large_decimals() -> None:
    responses = token_responses()
    responses["decimals()"] = h(["uint8"], [100])
    client, _ = make_client(responses)
    metadata = get_token_metadata(client, CONTRACT)
    assert metadata.decimals == 100
    assert metadata.formatted_total_supply is None


def test_pair_reserves() -> None:
    client, requests = make_client(pair_responses())
    pair = get_pair_reserves(client, CONTRACT, "0x10")
    assert pair.token0 == to_checksum_address(TOKEN0)
    assert pair.token1 == to_checksum_address(TOKEN1)
    assert (pair.reserve0, pair.reserve1, pair.block_timestamp_last) == (1000, 2000, 1_700_000_000)
    assert pair.to_dict()["address"] == to_checksum_address(CONTRACT)
    assert [request["params"][1] for request in requests] == ["0x10"] * 3


@pytest.mark.parametrize("signature", list(token_responses()))
@pytest.mark.parametrize(
    "bad",
    [
        "0x",
        "0x1234",
        "not hex",
        None,
        {"error": {"code": 3, "message": "execution reverted"}},
    ],
)
def test_token_bad_responses(signature, bad) -> None:
    responses = token_responses()
    responses[signature] = bad
    client, _ = make_client(responses)
    with pytest.raises(RpcError):
        get_token_metadata(client, CONTRACT)


@pytest.mark.parametrize("signature", list(pair_responses()))
@pytest.mark.parametrize(
    "bad",
    [
        "0x",
        "0x1234",
        {"error": {"code": 3, "message": "execution reverted"}},
    ],
)
def test_pair_bad_responses(signature, bad) -> None:
    responses = pair_responses()
    responses[signature] = bad
    client, _ = make_client(responses)
    with pytest.raises(RpcError, match=re.escape(signature)):
        get_pair_reserves(client, CONTRACT)


@pytest.mark.parametrize(
    ("reader", "responses", "signature", "bad"),
    [
        (get_token_metadata, token_responses, "decimals()", h(["uint256"], [256])),
        (get_token_metadata, token_responses, "name()", h(["string"], ["USD Coin"])[:-64]),
        (get_token_metadata, token_responses, "symbol()", "0x" + (b"AB" + bytes(2) + b"C").ljust(32, bytes(1)).hex()),
        (get_pair_reserves, pair_responses, "getReserves()", h(["uint256", "uint256"], [1, 2])),
        (get_pair_reserves, pair_responses, "getReserves()", h(["uint256"] * 3, [2**112, 1, 1])),
        (get_pair_reserves, pair_responses, "getReserves()", h(["uint256"] * 3, [1, 1, 2**32])),
        (get_pair_reserves, pair_responses, "token0()", h(["uint256"], [2**160])),
    ],
)
def test_invalid_abi_values(reader, responses, signature, bad) -> None:
    data = responses()
    data[signature] = bad
    client, _ = make_client(data)
    with pytest.raises(RpcError, match="invalid"):
        reader(client, CONTRACT)


def test_invalid_input_does_not_call_rpc() -> None:
    client, requests = make_client({})
    for reader in (get_token_metadata, get_pair_reserves):
        with pytest.raises(ValueError):
            reader(client, "invalid")
        with pytest.raises(ValueError):
            reader(client, CONTRACT, "invalid block")
    assert requests == []
