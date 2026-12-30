import io
import json

import pytest

from base_toolkit import cli, cli_extensions
from base_toolkit.codec import encode, function_selector
from base_toolkit.multicall import MULTICALL3_ADDRESS
from base_toolkit.rpc import RpcClient

TOKEN = "0x" + "11" * 20
ADDRESS = "0xC02aaA39b223FE8D0A0e5C4F27eAD9083C756Cc2"

TYPED = {
    "types": {
        "EIP712Domain": [{"name": "name", "type": "string"}, {"name": "chainId", "type": "uint256"}],
        "Note": [{"name": "contents", "type": "bytes"}],
    },
    "primaryType": "Note",
    "domain": {"name": "Demo", "chainId": 8453},
    "message": {"contents": "0x0102"},
}


def siwe_message(chain: int = 8453) -> str:
    return "\n".join([
        "example.com wants you to sign in with your Ethereum account:",
        ADDRESS,
        "",
        "",
        "URI: https://example.com",
        "Version: 1",
        f"Chain ID: {chain}",
        "Nonce: abcdefgh",
        "Issued At: 2021-09-30T16:25:24Z",
    ])


def invoke(capsys, *args: str):
    code = cli.main(list(args))
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def success(capsys, *args: str):
    code, out, err = invoke(capsys, *args)
    assert code == 0, err
    assert err == ""
    return json.loads(out)


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def forbidden(network):
        raise AssertionError(f"unexpected RPC client for {network}")

    monkeypatch.setattr(cli_extensions, "RpcClient", forbidden)


def mock_rpc(monkeypatch, responses, target=TOKEN):
    indexed = {function_selector(key): value for key, value in responses.items()}
    requests = []

    def factory(network):
        def transport(url, payload, timeout):
            request = json.loads(payload)
            requests.append(request)
            assert request["method"] == "eth_call"
            assert request["params"][0]["to"].lower() == target.lower()
            response = indexed[request["params"][0]["data"]]
            body = {"jsonrpc": "2.0", "id": request["id"]}
            if response is None:
                body["error"] = {"code": 3, "message": "execution reverted"}
            else:
                body["result"] = response
            return json.dumps(body).encode()

        return RpcClient(network, transport=transport)

    monkeypatch.setattr(cli_extensions, "RpcClient", factory)
    return requests


def h(kind: str, value) -> str:
    return "0x" + encode([kind], [value]).hex()


def test_units_both_directions(capsys) -> None:
    expected = {"base_units": 1234500000, "decimals": 6, "amount": "1234.5", "formatted": "1,234.500000 USDC"}
    assert success(capsys, "units", "--decimals", "6", "--amount", "1234.5", "--symbol", "USDC") == expected
    assert success(capsys, "units", "--decimals", "6", "--base-units", "1234500000", "--symbol", "USDC") == expected


def test_multicall_encode_and_decode(capsys) -> None:
    calls = [{"target": TOKEN, "call_data": "0x313ce567", "allow_failure": True}]
    encoded = success(capsys, "multicall", "--encode", json.dumps(calls))
    assert encoded["to"] == MULTICALL3_ADDRESS
    assert encoded["data"].startswith("0x82ad56cb")
    decoded = success(capsys, "multicall", "--decode-call", encoded["data"])
    assert decoded["calls"][0]["target"].lower() == TOKEN
    assert decoded["calls"][0]["call_data"] == "0x313ce567"
    assert decoded["calls"][0]["allow_failure"] is True

    response = h("(bool,bytes)[]", [(True, bytes([1])), (False, b"")])
    assert success(capsys, "multicall", "--decode", response) == {
        "results": [
            {"success": True, "return_data": "0x01"},
            {"success": False, "return_data": "0x"},
        ]
    }


def test_eip712_hash(capsys, tmp_path, monkeypatch) -> None:
    from base_toolkit.eip712 import hash_typed_data

    result = success(capsys, "eip712-hash", "--data", json.dumps(TYPED))
    assert result["digest"] == "0x" + hash_typed_data(TYPED).hex()
    assert len(result["domain_separator"]) == 66
    assert len(result["message_hash"]) == 66
    path = tmp_path / "typed.json"
    path.write_text(json.dumps(TYPED), encoding="utf-8")
    assert success(capsys, "eip712-hash", "--file", str(path)) == result
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(TYPED)))
    assert success(capsys, "eip712-hash", "--file", "-") == result


def test_siwe_parse(capsys, tmp_path) -> None:
    message = siwe_message(84532)
    result = success(capsys, "siwe-parse", "--message", message, "--require-base")
    assert result["address"] == ADDRESS
    assert result["chain_id"] == 84532
    assert result["is_base_chain"] is True
    path = tmp_path / "siwe.txt"
    path.write_bytes(message.encode())
    assert success(capsys, "siwe-parse", "--file", str(path)) == result

    other = siwe_message(1)
    assert success(capsys, "siwe-parse", "--message", other)["is_base_chain"] is False
    code, out, err = invoke(capsys, "siwe-parse", "--message", other, "--require-base")
    assert code == 1
    assert out == ""
    assert "not Base" in err


def test_erc20_metadata(capsys, monkeypatch) -> None:
    requests = mock_rpc(monkeypatch, {
        "name()": h("string", "Demo Token"),
        "symbol()": h("string", "DEMO"),
        "decimals()": h("uint8", 2),
        "totalSupply()": h("uint256", 12345),
    })
    result = success(capsys, "erc20-meta", "--contract", TOKEN, "--network", "base-sepolia", "--block", "10")
    assert result["network"] == "base-sepolia"
    assert result["symbol"] == "DEMO"
    assert result["formatted_total_supply"] == "123.45"
    assert all(request["params"][1] == "0xa" for request in requests)


def test_pair_reserves_and_revert(capsys, monkeypatch) -> None:
    reserves = "0x" + encode(["uint112", "uint112", "uint32"], [10, 20, 30]).hex()
    responses = {
        "token0()": h("address", TOKEN),
        "token1()": h("address", ADDRESS),
        "getReserves()": reserves,
    }
    mock_rpc(monkeypatch, responses)
    result = success(capsys, "pair-reserves", "--pair", TOKEN)
    assert result["network"] == "base"
    assert (result["reserve0"], result["reserve1"], result["block_timestamp_last"]) == (10, 20, 30)

    responses["getReserves()"] = None
    mock_rpc(monkeypatch, responses)
    code, out, err = invoke(capsys, "pair-reserves", "--pair", TOKEN)
    assert code == 1
    assert out == ""
    assert "execution reverted" in err

    mock_rpc(monkeypatch, {"name()": "0x"})
    code, out, err = invoke(capsys, "erc20-meta", "--contract", TOKEN)
    assert code == 1
    assert out == ""
    assert "invalid name() response" in err


@pytest.mark.parametrize(
    "args",
    [
        ["units", "--decimals", "6", "--amount", "0.0000001"],
        ["units", "--decimals", "6", "--base-units", "1.5"],
        ["multicall", "--encode", "{}"],
        ["multicall", "--decode", "0x"],
        ["eip712-hash", "--data", "[]"],
        ["eip712-hash", "--data", "{"],
        ["eip712-hash", "--data", '{"types": {}, "types": {}}'],
        ["siwe-parse", "--message", "not a message"],
    ],
)
def test_error_exits(capsys, args) -> None:
    code, out, err = invoke(capsys, *args)
    assert code == 1
    assert out == ""
    assert err.strip()


def test_missing_file(capsys, tmp_path) -> None:
    code, out, err = invoke(capsys, "siwe-parse", "--file", str(tmp_path / "missing.txt"))
    assert code == 1
    assert out == ""
    assert "cannot read" in err


@pytest.mark.parametrize(
    "args",
    [
        ["units", "--decimals", "6"],
        ["units", "--decimals", "6", "--amount", "1", "--base-units", "1"],
        ["multicall"],
        ["erc20-meta"],
    ],
)
def test_argument_errors(capsys, args) -> None:
    with pytest.raises(SystemExit) as exc:
        cli.main(args)
    assert exc.value.code == 2


def test_existing_command_still_works(capsys) -> None:
    assert success(capsys, "checksum", "--address", ADDRESS)["address"] == ADDRESS
