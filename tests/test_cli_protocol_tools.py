import json

import pytest

from base_toolkit import cli, cli_extensions
from base_toolkit.codec import encode, function_selector
from base_toolkit.l1block import L1_BLOCK
from base_toolkit.merkle import merkle_proof, merkle_root
from base_toolkit.keccak import keccak256

VAULT = "0x" + "11" * 20
ASSET = "0x" + "ab" * 20
FEED = "0x" + "22" * 20
OWNER = "0x" + "33" * 20
SPENDER = "0x" + "44" * 20


def invoke(capsys, *args: str):
    code = cli.main(list(args))
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def success(capsys, *args: str):
    code, out, err = invoke(capsys, *args)
    assert code == 0, err
    assert err == ""
    return json.loads(out)


def h(types, values) -> str:
    return "0x" + encode(types, values).hex()


def mock_rpc(monkeypatch, responses, target):
    indexed = {function_selector(signature): response for signature, response in responses.items()}

    def factory(network):
        def transport(url, payload, timeout):
            request = json.loads(payload)
            assert request["method"] == "eth_call"
            assert request["params"][0]["to"].lower() == target.lower()
            selector = request["params"][0]["data"][:10]
            body = {"jsonrpc": "2.0", "id": request["id"]}
            if selector not in indexed:
                body["error"] = {"message": "execution reverted"}
            else:
                body["result"] = indexed[selector]
            return json.dumps(body).encode()

        from base_toolkit.rpc import RpcClient

        return RpcClient(network, transport=transport)

    monkeypatch.setattr(cli_extensions, "RpcClient", factory)


def test_vault_and_quote_commands(capsys, monkeypatch):
    mock_rpc(
        monkeypatch,
        {
            "asset()": h(["address"], [ASSET]),
            "totalAssets()": h(["uint256"], [200]),
            "totalSupply()": h(["uint256"], [100]),
            "decimals()": h(["uint8"], [18]),
            "convertToShares(uint256)": h(["uint256"], [50]),
            "previewDeposit(uint256)": h(["uint256"], [49]),
        },
        VAULT,
    )
    state = success(capsys, "vault", "--vault", VAULT)
    assert state["total_assets"] == 200
    assert state["asset"].lower() == ASSET
    quote = success(capsys, "vault-quote", "--vault", VAULT, "--assets", "100")
    assert quote["convert_to_shares"] == 50
    assert quote["preview_deposit"] == 49


def test_price_feed_and_l1_block_commands(capsys, monkeypatch):
    mock_rpc(
        monkeypatch,
        {
            "description()": h(["string"], ["ETH / USD"]),
            "decimals()": h(["uint8"], [8]),
            "version()": h(["uint256"], [4]),
            "latestRoundData()": h(
                ["uint80", "int256", "uint256", "uint256", "uint80"],
                [5, 2000_00000000, 10, 100, 5],
            ),
        },
        FEED,
    )
    feed = success(capsys, "price-feed", "--feed", FEED, "--now", "150", "--max-age", "100")
    assert feed["formatted_answer"] == "2000"
    assert feed["stale"] is False

    mock_rpc(
        monkeypatch,
        {
            "number()": h(["uint64"], [9]),
            "timestamp()": h(["uint64"], [8]),
            "basefee()": h(["uint256"], [7]),
            "hash()": h(["bytes32"], [bytes.fromhex("cd" * 32)]),
            "sequenceNumber()": h(["uint64"], [6]),
        },
        L1_BLOCK,
    )
    attrs = success(capsys, "l1-block")
    assert attrs["number"] == 9
    assert attrs["sequence_number"] == 6
    assert attrs["blob_basefee"] is None


def test_offline_merkle_and_permit_commands(capsys):
    leaves = [keccak256(bytes([i])) for i in range(3)]
    root = merkle_root(leaves)
    proof = merkle_proof(leaves, 1)
    result = success(
        capsys,
        "merkle-verify",
        "--leaf",
        "0x" + leaves[1].hex(),
        "--root",
        "0x" + root.hex(),
        "--proof",
        json.dumps(["0x" + node.hex() for node in proof]),
    )
    assert result["valid"] is True
    assert result["computed_root"] == "0x" + root.hex()

    digest = success(
        capsys,
        "permit-hash",
        "--token-name",
        "USD Coin",
        "--version",
        "2",
        "--chain-id",
        "8453",
        "--token",
        VAULT,
        "--owner",
        OWNER,
        "--spender",
        SPENDER,
        "--value",
        "1000",
        "--nonce",
        "0",
        "--deadline",
        "1800000000",
    )
    assert digest["digest"].startswith("0x")
    assert len(digest["digest"]) == 66
    assert digest["typed_data"]["primaryType"] == "Permit"


def test_permit_nonce_command(capsys, monkeypatch):
    mock_rpc(
        monkeypatch,
        {
            "nonces(address)": h(["uint256"], [3]),
            "DOMAIN_SEPARATOR()": h(["bytes32"], [bytes.fromhex("55" * 32)]),
        },
        VAULT,
    )
    record = success(capsys, "permit-nonce", "--token", VAULT, "--owner", OWNER)
    assert record["nonce"] == 3
    assert record["domain_separator"] == "0x" + "55" * 32


def test_price_feed_requires_both_staleness_flags(capsys, monkeypatch):
    mock_rpc(
        monkeypatch,
        {
            "description()": h(["string"], ["ETH / USD"]),
            "decimals()": h(["uint8"], [8]),
            "version()": h(["uint256"], [4]),
            "latestRoundData()": h(
                ["uint80", "int256", "uint256", "uint256", "uint80"],
                [5, 1, 10, 100, 5],
            ),
        },
        FEED,
    )
    code, out, err = invoke(capsys, "price-feed", "--feed", FEED, "--now", "150")
    assert code == 1
    assert "--now and --max-age" in err
