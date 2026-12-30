import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def run_example(name: str) -> dict:
    env = dict(os.environ)
    existing = env.get("PYTHONPATH")
    env["PYTHONPATH"] = str(ROOT / "src") + (os.pathsep + existing if existing else "")
    # Block network access inside the example subprocess.
    runner = (
        "import runpy, socket, sys\n"
        "def blocked(*args, **kwargs):\n"
        "    raise RuntimeError('network access is disabled')\n"
        "socket.socket.connect = blocked\n"
        "sys.argv = [sys.argv[1]]\n"
        "runpy.run_path(sys.argv[0], run_name='__main__')\n"
    )
    completed = subprocess.run(
        [sys.executable, "-c", runner, str(ROOT / "examples" / name)],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    return json.loads(completed.stdout)


def test_offline_messages_example() -> None:
    result = run_example("offline_messages.py")
    from base_toolkit.keccak import keccak256

    expected = keccak256(
        bytes([0x19, 0x01])
        + bytes.fromhex(result["domain_separator"][2:])
        + bytes.fromhex(result["message_hash"][2:])
    )
    assert result["digest"] == "0x" + expected.hex()
    assert result["siwe"]["domain"] == "example.com"
    assert result["siwe"]["is_base_chain"] is True


def test_offline_token_reads_example() -> None:
    result = run_example("offline_token_reads.py")
    assert result["simulated"] is True
    assert result["token"]["symbol"] == "USDC"
    assert result["token"]["formatted_total_supply"] == "1000"
    assert result["pair"]["formatted_reserve0"] == "2 WETH"
    assert result["pair"]["formatted_reserve1"] == "5000 USDC"
    assert result["multicall_data"].startswith("0x82ad56cb")
    assert [item["success"] for item in result["multicall_results"]] == [True, False]
    assert int(result["multicall_results"][0]["return_data"], 16) == 6


def test_new_documented_python_examples() -> None:
    text = (ROOT / "docs" / "advanced.md").read_text(encoding="utf-8")
    section = text.split("### Token units", 1)[1]
    fence = chr(96) * 3
    blocks = re.findall(fence + r"python\n(.*?)" + fence, section, re.S)
    assert len(blocks) == 4
    for block in blocks:
        exec(compile(block, "docs/advanced.md", "exec"), {})
