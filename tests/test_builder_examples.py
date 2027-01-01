import json
import os
import subprocess
import sys
from pathlib import Path

from base_toolkit.messages import hash_personal_message_hex

ROOT = Path(__file__).resolve().parents[1]


def test_offline_builder_reads_example() -> None:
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
        [sys.executable, "-c", runner, str(ROOT / "examples" / "offline_builder_reads.py")],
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
    assert result["personal_digest"] == hash_personal_message_hex("hello")
    assert result["v3_price_at_q96"] == "1.000000000000000000"
