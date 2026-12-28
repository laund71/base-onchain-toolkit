import json

from base_toolkit import cli

OWNER = "0x5810557e386229a169c330e99a032952f468dc49"


def test_checksum_command(capsys):
    assert cli.main(["checksum", "--address", OWNER]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["address"].lower() == OWNER
    assert payload["input_accepted"] is True


def test_checksum_command_rejects_bad_address(capsys):
    assert cli.main(["checksum", "--address", "0x1234"]) == 1
    assert "address" in capsys.readouterr().err


def test_basename_requires_one_input(capsys):
    assert cli.main(["basename"]) == 1
    assert "exactly one" in capsys.readouterr().err


def test_block_command(monkeypatch, capsys):
    class FakeBlock:
        number = 16
        hash = "0x" + "11" * 32
        timestamp = 100
        gas_used = 21000
        gas_limit = 30_000_000
        base_fee_per_gas = 5
        transaction_count = 2

    class FakeClient:
        def __init__(self, network):
            self.network = type("N", (), {"name": "base", "chain_id": 8453})()

    monkeypatch.setattr(cli, "RpcClient", FakeClient)
    monkeypatch.setattr(cli, "get_block", lambda client, block: FakeBlock())
    assert cli.main(["block", "--block", "16"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["number"] == 16
    assert payload["transaction_count"] == 2


def test_nft_requires_owner_or_token(capsys):
    assert cli.main(["nft", "--contract", OWNER]) == 1
    assert "--owner" in capsys.readouterr().err
