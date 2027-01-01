import json

from base_toolkit import cli, cli_extensions
from base_toolkit.codec import encode, function_selector
from base_toolkit.erc1271 import ERC1271_MAGIC_VALUE
from base_toolkit.messages import hash_personal_message_hex
from base_toolkit.royalties import ERC2981_INTERFACE_ID

CONTRACT = "0x" + "11" * 20
RECEIVER = "0x" + "ab" * 20
TOKEN0 = "0x" + "aa" * 20
TOKEN1 = "0x" + "bb" * 20
OWNER = "0x" + "33" * 20
ACCOUNT = "0x" + "44" * 20
DIGEST = "0x" + "cd" * 32


def success(capsys, *args: str):
    code = cli.main(list(args))
    captured = capsys.readouterr()
    assert code == 0, captured.err
    assert captured.err == ""
    return json.loads(captured.out)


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


def test_personal_hash_command(capsys):
    result = success(capsys, "personal-hash", "--message", "hello")
    assert result["digest"] == hash_personal_message_hex("hello")
    assert result["payload"].startswith("0x")


def test_royalty_and_domain_commands(capsys, monkeypatch):
    mock_rpc(
        monkeypatch,
        {
            "royaltyInfo(uint256,uint256)": h(["address", "uint256"], [RECEIVER, 500]),
            "supportsInterface(bytes4)": h(["bool"], [True]),
        },
        CONTRACT,
    )
    royalty = success(
        capsys,
        "royalty",
        "--contract",
        CONTRACT,
        "--token-id",
        "3",
        "--sale-price",
        "10000",
        "--check-interface",
    )
    assert royalty["royalty_amount"] == 500
    assert royalty["royalty_bps"] == 500
    assert royalty["supports_erc2981"] is True
    assert ERC2981_INTERFACE_ID == "0x2a55205a"

    mock_rpc(
        monkeypatch,
        {
            "eip712Domain()": h(
                ["bytes1", "string", "string", "uint256", "address", "bytes32", "uint256[]"],
                [b"\x0f", "USD Coin", "2", 8453, CONTRACT, bytes(32), []],
            )
        },
        CONTRACT,
    )
    domain = success(capsys, "eip712-domain", "--contract", CONTRACT)
    assert domain["name"] == "USD Coin"
    assert domain["chain_id"] == 8453
    assert domain["present"]["version"] is True


def test_v3_pool_and_signature_commands(capsys, monkeypatch):
    mock_rpc(
        monkeypatch,
        {
            "token0()": h(["address"], [TOKEN0]),
            "token1()": h(["address"], [TOKEN1]),
            "fee()": h(["uint24"], [500]),
            "tickSpacing()": h(["int24"], [10]),
            "liquidity()": h(["uint128"], [9]),
            "slot0()": h(
                ["uint160", "int24", "uint16", "uint16", "uint16", "uint8", "bool"],
                [2**96, 4, 0, 1, 1, 0, True],
            ),
        },
        CONTRACT,
    )
    pool = success(capsys, "v3-pool", "--pool", CONTRACT)
    assert pool["fee"] == 500
    assert pool["tick"] == 4
    assert pool["price_token1_per_token0"].startswith("1.")

    mock_rpc(
        monkeypatch,
        {"isValidSignature(bytes32,bytes)": h(["bytes4"], [bytes.fromhex(ERC1271_MAGIC_VALUE[2:])])},
        CONTRACT,
    )
    checked = success(
        capsys,
        "erc1271",
        "--contract",
        CONTRACT,
        "--hash",
        DIGEST,
        "--signature",
        "0x1234",
    )
    assert checked["valid"] is True


def test_owner_and_role_commands(capsys, monkeypatch):
    mock_rpc(
        monkeypatch,
        {
            "owner()": h(["address"], [OWNER]),
            "hasRole(bytes32,address)": h(["bool"], [True]),
            "getRoleAdmin(bytes32)": h(["bytes32"], [bytes(32)]),
        },
        CONTRACT,
    )
    owner = success(capsys, "contract-owner", "--contract", CONTRACT)
    assert owner["owner"].lower() == OWNER
    role = success(
        capsys,
        "has-role",
        "--contract",
        CONTRACT,
        "--role",
        "MINTER_ROLE",
        "--account",
        ACCOUNT,
    )
    assert role["has_role"] is True
    assert role["role_admin"] == "0x" + "00" * 32
