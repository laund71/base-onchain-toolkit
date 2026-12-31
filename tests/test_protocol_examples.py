import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_offline_protocol_reads_example() -> None:
    env = dict(os.environ)
    existing = env.get("PYTHONPATH")
    env["PYTHONPATH"] = str(ROOT / "src") + (os.pathsep + existing if existing else "")
    runner = (
        "import runpy, socket, sys\n"
        "def blocked(*args, **kwargs):\n"
        "    raise RuntimeError('network access is disabled')\n"
        "socket.socket.connect = blocked\n"
        "sys.argv = [sys.argv[1]]\n"
        "runpy.run_path(sys.argv[0], run_name='__main__')\n"
    )
    completed = subprocess.run(
        [sys.executable, "-c", runner, str(ROOT / "examples" / "offline_protocol_reads.py")],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    result = json.loads(completed.stdout)
    assert result["simulated"] is True
    assert result["merkle_proof_valid"] is True
    assert result["vault_shares_for_100_assets"] == 100 * 101 // 201
    assert result["permit_digest"].startswith("0x")
    assert len(result["permit_digest"]) == 66
