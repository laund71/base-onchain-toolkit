import json

import pytest

from base_toolkit import cli, cli_extensions
from base_toolkit.codec import decode_call, encode, function_selector
from base_toolkit.keccak import keccak256
from base_toolkit.rpc import RpcClient

A = "0x" + "aa" * 20
B = "0x" + "bb" * 20
POOL = "0x" + "11" * 20
FACTORY = "0x" + "22" * 20
UID = "0x" + "33" * 32
SCHEMA = "0x" + "44" * 32
SENTINEL = "0x" + "00" * 19 + "01"


def success(capsys, *args):
    code = cli.main(list(args))
    captured = capsys.readouterr()
    assert code == 0, captured.err
    assert captured.err == ""
    return json.loads(captured.out)


def failure(capsys, *args):
    code = cli.main(list(args))
    captured = capsys.readouterr()
    assert code == 1
    assert captured.out == ""
    return captured.err


@pytest.fixture
def rpc(monkeypatch):
    state = {"requests": [], "network": None}

    def factory(network):
        state["network"] = network

        def transport(url, payload, timeout):
            req = json.loads(payload)
            state["requests"].append(req)
            method = req["method"]
            if method == "eth_blockNumber":
                result = "0x10"
            elif method == "eth_getBalance":
                result = "0x5"
            elif method == "eth_getStorageAt":
                slot = int(req["params"][1], 16)
                array_start = int.from_bytes(keccak256((2).to_bytes(32, "big")), "big")
                words = {
                    0: ((0x1234 << 8) | 9).to_bytes(32, "big"),
                    1: b"hello" + bytes(26) + bytes([10]),
                    2: (2).to_bytes(32, "big"),
                    array_start: (8 + (9 << 8)).to_bytes(32, "big"),
                    3: b"\xff" + bytes(30) + bytes([2]),
                }
                result = "0x" + words.get(slot, bytes(32)).hex()
            else:
                assert method == "eth_call"
                data = req["params"][0]["data"]
                responses = {
                    "resolver(bytes32)": (["address"], [FACTORY]),
                    "text(bytes32,string)": (["string"], ["hello"]),
                    "addr(bytes32,uint256)": (["bytes"], [bytes.fromhex(A[2:])]),
                    "contenthash(bytes32)": (["bytes"], [b""]),
                    "getOwners()": (["address[]"], [[A, B]]),
                    "getThreshold()": (["uint256"], [2]),
                    "nonce()": (["uint256"], [3]),
                    "VERSION()": (["string"], ["1.4.1"]),
                    "getModulesPaginated(address,uint256)": (["address[]", "address"], [[], SENTINEL]),
                    "metadata()": (
                        ["uint256", "uint256", "uint256", "uint256", "bool", "address", "address"],
                        [10**18, 10**6, 10000, 20000, True, A, B],
                    ),
                    "factory()": (["address"], [FACTORY]),
                    "getFee(address,bool)": (["uint256"], [5]),
                    "getAmountOut(uint256,address)": (["uint256"], [99]),
                    "getAttestation(bytes32)": (
                        ["(bytes32,bytes32,uint64,uint64,uint64,bytes32,address,address,bool,bytes)"],
                        [(bytes.fromhex(UID[2:]), bytes.fromhex(SCHEMA[2:]), 1, 0, 0, bytes(32),
                          A, B, True, encode(["bool"], [True]))],
                    ),
                    "getSchema(bytes32)": (
                        ["(bytes32,address,bool,string)"],
                        [(bytes.fromhex(SCHEMA[2:]), A, True, "bool trusted")],
                    ),
                }
                if data[:10] == function_selector("getPool(address,address,bool)"):
                    _, _, stable = decode_call("getPool(address,address,bool)", data)
                    types, values = ["address"], [POOL if stable else "0x" + "00" * 20]
                else:
                    matches = [v for k, v in responses.items() if function_selector(k) == data[:10]]
                    assert matches, data
                    types, values = matches[0]
                result = "0x" + encode(types, values).hex()
            return json.dumps({"jsonrpc": "2.0", "id": req["id"], "result": result}).encode()

        return RpcClient(network, rpc_urls=["https://example.invalid"], transport=transport)

    monkeypatch.setattr(cli_extensions, "RpcClient", factory)
    return state


def test_offline_eas_and_storage_commands(capsys, rpc):
    schema = "address recipient,bytes payload"
    encoded = success(capsys, "eas-encode", "--schema", schema,
                      "--values", json.dumps({"recipient": A, "payload": "0x01"}))
    decoded = success(capsys, "eas-decode", "--schema", schema, "--data", encoded["data"])
    assert decoded["data"]["recipient"].lower() == A
    assert decoded["data"]["payload"] == "0x01"

    layout = success(capsys, "storage-slot", "--types", '["uint8","bool"]')
    assert [item["offset"] for item in layout["locations"]] == [0, 1]
    mapping = success(capsys, "storage-slot", "--slot", "2", "--key-type", "string", "--key", '"alice"')
    assert mapping["slot"] == "0x" + keccak256(b"alice" + (2).to_bytes(32, "big")).hex()
    byte_mapping = success(capsys, "storage-slot", "--slot", "2", "--key-type", "bytes", "--key", '"0x616c696365"')
    assert byte_mapping == mapping
    assert success(capsys, "storage-slot", "--element-type", "uint8", "--index", "3", "--fixed-size", "4")["offset"] == 3
    assert success(capsys, "storage-slot", "--namespace", "example.storage")["slot"].endswith("00")
    content = "0xe30101701220" + "11" * 32
    assert success(capsys, "contenthash", "--data", content)["contenthash"]["protocol"] == "ipfs"
    assert rpc["requests"] == []


def test_network_record_and_attestation_commands(capsys, rpc):
    result = success(capsys, "basename-records", "--network", "base-sepolia", "--name", "alice.base.eth",
                     "--key", "description", "--evm-chain", "84532", "--content")
    assert result["network"] != "base"
    assert rpc["network"] == "base-sepolia"
    assert result["text"] == {"description": "hello"}
    assert list(result["addresses"].values())[0].lower() == A
    assert result["contenthash"] is None
    decoded = success(capsys, "eas-decode", "--uid", UID)
    assert decoded["result"]["data"] == {"trusted": True}


def test_storage_read_commands(capsys, rpc):
    common = ["storage-read", "--contract", POOL]
    assert success(capsys, *common, "--slot", "0", "--type", "bytes2", "--offset", "1")["value"] == "0x1234"
    assert success(capsys, *common, "--slot", "1", "--string")["value"] == "hello"
    assert success(capsys, *common, "--slot", "1", "--bytes")["value"] == "0x68656c6c6f"
    assert success(capsys, *common, "--slot", "2", "--array", "uint8", "--start", "1")["values"] == [9]
    assert "UTF-8" in failure(capsys, *common, "--slot", "3", "--string")


def test_safe_and_aerodrome_commands(capsys, rpc):
    safe = success(capsys, "safe", "--safe", POOL, "--owner", B)
    assert safe["is_owner"] is True
    assert safe["balance_wei"] == 5
    common = ["aerodrome-find", "--factory", FACTORY, "--token-a", A, "--token-b", B]
    assert success(capsys, *common)["pool"] is None
    assert success(capsys, *common, "--stable")["pool"].lower() == POOL
    pool = success(capsys, "aerodrome-pool", "--pool", POOL, "--token-in", A, "--amount-in", "50")
    assert pool["quote"]["amount_out"] == 99
    assert pool["curve"] == "stable"


@pytest.mark.parametrize("args", [
    ["eas-decode"],
    ["eas-decode", "--uid", UID, "--schema", ""],
    ["eas-encode", "--schema", "uint8 a", "--values", '{"a":1,"a":2}'],
    ["eas-encode", "--schema", "", "--values", "bad"],
    ["storage-slot", "--types", '["uint8"]', "--key", "1"],
    ["storage-slot", "--key-type", "uint8"],
    ["storage-slot", "--element-type", "uint8"],
    ["storage-read", "--contract", POOL, "--slot", "0", "--type", "string"],
    ["storage-read", "--contract", POOL, "--slot", "0", "--bytes", "--limit", "2"],
])
def test_invalid_cli_combinations(capsys, rpc, args):
    failure(capsys, *args)
    assert rpc["requests"] == []
