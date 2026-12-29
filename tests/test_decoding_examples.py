import json
import re
import runpy
import shlex
from pathlib import Path

from base_toolkit import cli
from base_toolkit.codec import encode, encode_call
from base_toolkit.events import ERC20_TRANSFER

ROOT = Path(__file__).resolve().parents[1]


def load(name):
    return runpy.run_path(str(ROOT / "examples" / name), run_name="not_main")["main"]


def test_offline_calldata_example(capsys):
    main = load("decode_calldata.py")
    assert main(["decode_calldata.py"]) == 0
    default = json.loads(capsys.readouterr().out)
    assert default["arguments"][1] == 1_000_000

    data = encode_call("store(bytes)", [b"\x01\x02"])
    assert main(["decode_calldata.py", "store(bytes)", data]) == 0
    assert json.loads(capsys.readouterr().out)["arguments"] == ["0x0102"]
    assert main(["decode_calldata.py", "store(bytes)", "0x00"]) == 1
    assert main(["decode_calldata.py", "extra"]) == 2


def test_transfer_example(monkeypatch, capsys):
    from base_toolkit import rpc

    calls = []

    def transport(url, payload, timeout):
        request = json.loads(payload)
        calls.append(request)
        if request["method"] == "eth_blockNumber":
            result = "0x14"
        else:
            query = request["params"][0]
            assert (query["fromBlock"], query["toBlock"]) == ("0x12", "0x14")
            result = [{
                "address": query["address"],
                "topics": [
                    ERC20_TRANSFER.topic,
                    ERC20_TRANSFER.topic_for("from", "0x" + "11" * 20),
                    ERC20_TRANSFER.topic_for("to", "0x" + "22" * 20),
                ],
                "data": "0x" + encode(["uint256"], [7]).hex(),
                "blockNumber": "0x13",
                "transactionHash": "0x" + "ab" * 32,
            }]
        return json.dumps({"jsonrpc": "2.0", "id": request["id"], "result": result}).encode()

    monkeypatch.setattr(rpc, "_default_transport", transport)
    assert load("read_transfers.py")(["WETH", "--blocks", "3"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert len(calls) == 2
    assert result[0]["arguments"]["value"] == 7


def test_documented_commands_parse():
    text = (ROOT / "docs" / "advanced.md").read_text(encoding="utf-8")
    text = text.replace("\\\n", " ")
    parser = cli._build_parser()
    commands = [line for line in text.splitlines() if line.startswith("python -m base_toolkit ")]
    assert commands
    parsed = {parser.parse_args(shlex.split(line)[3:]).command for line in commands}
    from base_toolkit.cli_extensions import COMMANDS

    assert parsed == COMMANDS


def test_documented_abi_example():
    text = (ROOT / "docs" / "advanced.md").read_text(encoding="utf-8")
    marker = chr(96) * 3
    blocks = re.findall(marker + r"python\n(.*?)" + marker, text, re.S)
    assert blocks
    exec(compile(blocks[0], "docs/advanced.md", "exec"), {})
