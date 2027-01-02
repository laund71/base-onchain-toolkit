import json
import os
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_offline_contract_data_example() -> None:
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
        [sys.executable, "-c", runner, str(ROOT / "examples" / "offline_contract_data.py")],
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
    assert result["attestation"]["score"] == 95
    assert result["storage"]["amount"] == 1234
    assert result["storage"]["enabled"] is True
    assert result["basename"]["text"]["url"] == "https://example.com"
    assert result["safe"]["threshold"] == 2
    assert result["safe"]["is_owner"] is True
    assert result["aerodrome"]["quote"]["amount_out"] == 1_992_000
    assert result["aerodrome"]["quote"]["minimum_output"] == 1_982_040
