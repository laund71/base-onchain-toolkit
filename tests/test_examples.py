import runpy
import sys
from pathlib import Path

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def test_checksum_example_prints_eip55(capsys, monkeypatch):
    monkeypatch.setattr(
        sys,
        "argv",
        ["checksum_address.py", "0x5aaeb6053f3e94c9b9a09f33669435e7ef1beaed"],
    )
    try:
        runpy.run_path(str(EXAMPLES / "checksum_address.py"), run_name="__main__")
    except SystemExit as exc:
        assert exc.code == 0
    assert capsys.readouterr().out.strip() == "0x5aAeb6053F3E94C9b9A09f33669435E7Ef1BeAed"


def test_checksum_example_usage_error(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["checksum_address.py"])
    try:
        runpy.run_path(str(EXAMPLES / "checksum_address.py"), run_name="__main__")
    except SystemExit as exc:
        assert exc.code == 2
    else:
        raise AssertionError("expected usage error")


def test_block_example_is_importable():
    namespace = runpy.run_path(str(EXAMPLES / "read_block.py"), run_name="not_main")
    assert callable(namespace["main"])
