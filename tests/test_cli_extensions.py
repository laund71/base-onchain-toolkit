import json

import pytest

from base_toolkit import cli
from base_toolkit.codec import encode, encode_call
from base_toolkit.rlp import encode_rlp
from base_toolkit.rpc import RpcClient

A = "0x" + "11" * 20
B = "0x" + "22" * 20


def invoke(capsys, args):
    status = cli.main(args)
    captured = capsys.readouterr()
    return status, json.loads(captured.out) if captured.out else None, captured.err


class FakeNode:
    def __init__(self, monkeypatch):
        self.calls = []
        self.handler = lambda method, params: None

        def transport(url, payload, timeout):
            request = json.loads(payload)
            self.calls.append((request["method"], request["params"]))
            result = self.handler(request["method"], request["params"])
            return json.dumps({"jsonrpc": "2.0", "id": request["id"], "result": result}).encode()

        self.networks = []

        def factory(network):
            self.networks.append(network)
            return RpcClient(network, transport=transport)

        monkeypatch.setattr("base_toolkit.cli_extensions.RpcClient", factory)


def test_abi_commands_round_trip(capsys):
    signature = "submit((address,bytes),uint256[])"
    values = [[A, "0x1234"], [1, 2]]
    status, encoded, _ = invoke(capsys, ["abi-encode", "--signature", signature, "--values", json.dumps(values)])
    assert status == 0
    status, decoded, _ = invoke(capsys, ["abi-decode", "--signature", signature, "--data", encoded["data"]])
    assert status == 0
    assert decoded == {"values": values}

    status, decoded, _ = invoke(capsys, [
        "abi-decode", "--types", '["uint8","bool"]',
        "--data", "0x" + encode(["uint8", "bool"], [3, True]).hex(),
    ])
    assert status == 0 and decoded == {"values": [3, True]}


def test_offline_decoder_commands(capsys):
    status, result, _ = invoke(capsys, ["decode-revert", "--data", encode_call("Error(string)", ["no"])])
    assert status == 0 and result["message"] == "no"

    raw = bytes([2]) + encode_rlp([8453, 0, 1, 2, 21000, bytes.fromhex(A[2:]), 3, b"", []])
    status, result, _ = invoke(capsys, ["decode-raw-tx", "--data", "0x" + raw.hex()])
    assert status == 0 and result["chain_id"] == 8453

    status, result, _ = invoke(capsys, ["decode-rlp", "--data", "0xc88363617483646f67"])
    assert status == 0 and result == {"value": ["0x636174", "0x646f67"]}

    status, result, _ = invoke(capsys, [
        "create-address", "--sender", "0x0000000000000000000000000000000000000000",
        "--salt", "0x" + "00" * 32, "--init-code", "0x00",
    ])
    assert status == 0 and result["address"] == "0x4D1A2e2bB4F88F0250f26Ffff098B0b30B26BF38"
    status, result, _ = invoke(capsys, ["create-address", "--sender", A, "--nonce", "0"])
    assert status == 0 and result["address"].startswith("0x")


def test_erc1155_command(monkeypatch, capsys):
    from base_toolkit.codec import decode_call, function_selector

    node = FakeNode(monkeypatch)

    def handler(method, params):
        data = params[0]["data"]
        if data[2:10] == function_selector("uri(uint256)")[2:]:
            return "0x" + encode(["string"], ["metadata/{id}"]).hex()
        assert decode_call("balanceOfBatch(address[],uint256[])", data) == ([B, B], [1, 2])
        return "0x" + encode(["uint256[]"], [[5, 6]]).hex()

    node.handler = handler
    status, result, _ = invoke(capsys, [
        "erc1155", "--network", "base-sepolia", "--contract", A, "--owner", B,
        "--token-id", "1", "--token-id", "2", "--uri",
    ])
    assert status == 0
    assert [entry["balance"] for entry in result] == [5, 6]
    assert result[1]["uri"] == "metadata/" + format(2, "064x")
    assert node.networks == ["base-sepolia"]


def test_log_commands(monkeypatch, capsys):
    from base_toolkit.events import EventDefinition

    node = FakeNode(monkeypatch)
    event = EventDefinition("Changed(uint256 value)")
    log = {"address": A, "topics": [event.topic], "data": "0x" + encode(["uint256"], [8]).hex()}
    unknown = {"address": A, "topics": [], "data": "0x"}

    def handler(method, params):
        if method == "eth_getTransactionReceipt":
            return {"logs": [log]}
        assert method == "eth_getLogs"
        if len(params[0]["topics"]):
            assert params[0]["topics"] == [[event.topic]]
        return [log, unknown]

    node.handler = handler
    args = ["logs", "--from-block", "1", "--to-block", "2", "--address", A, "--event", "Changed(uint256 value)"]
    status, result, _ = invoke(capsys, args)
    assert status == 0 and len(result) == 1
    assert result[0]["args"] == {"value": 8}

    status, result, _ = invoke(capsys, ["logs", "--from-block", "1", "--to-block", "2"])
    assert status == 0 and len(result) == 2

    status, result, _ = invoke(capsys, [
        "receipt-logs", "--hash", "0x" + "ab" * 32, "--event", "Changed(uint256 value)",
    ])
    assert status == 0 and result[0]["event"] == "Changed"


def test_contract_chain_and_fee_commands(monkeypatch, capsys):
    node = FakeNode(monkeypatch)

    def handler(method, params):
        if method == "eth_getCode":
            return "0x"
        if method == "eth_chainId":
            return hex(8453)
        if method == "eth_feeHistory":
            return {"oldestBlock": "0x1", "baseFeePerGas": ["0x2", "0x3"], "gasUsedRatio": [0.5]}
        raise AssertionError(method)

    node.handler = handler
    status, result, _ = invoke(capsys, ["contract", "--address", A, "--block", "1"])
    assert status == 0 and result["code_size"] == 0
    status, result, _ = invoke(capsys, ["chain-check"])
    assert status == 0 and result["matches"] is True
    status, result, error = invoke(capsys, ["chain-check", "--network", "base-sepolia"])
    assert status == 1 and result is None and "chain id mismatch" in error
    status, result, _ = invoke(capsys, ["fee-history", "--count", "1", "--percentiles", ""])
    assert status == 0 and result["next_base_fee"] == 3


@pytest.mark.parametrize(
    "args",
    [
        ["abi-encode", "--signature", "f(uint256)", "--values", "{}"],
        ["abi-encode", "--signature", "f(bytes)", "--values", '["bad"]'],
        ["abi-decode", "--types", '"uint256"', "--data", "0x"],
        ["create-address", "--sender", A, "--salt", "0x00"],
        ["create-address", "--sender", A, "--nonce", "1", "--salt", "0x00"],
        ["fee-history", "--percentiles", "abc"],
        ["contract", "--address", A, "--network", "unknown"],
    ],
)
def test_invalid_cli_inputs(monkeypatch, capsys, args):
    node = FakeNode(monkeypatch)
    status, result, error = invoke(capsys, args)
    assert status == 1
    assert result is None and error
    assert node.calls == []
