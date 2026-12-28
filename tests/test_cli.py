import json

import pytest

from base_toolkit import cli


def test_networks_command(capsys):
    assert cli.main(["networks"]) == 0
    payload = json.loads(capsys.readouterr().out)
    names = {row["name"]: row["chain_id"] for row in payload}
    assert names == {"base": 8453, "base-sepolia": 84532}
    assert payload[0]["predeploys"]["GasPriceOracle"] == "0x420000000000000000000000000000000000000F"


def test_guild_check_from_metrics(capsys):
    code = cli.main(
        [
            "guild-check",
            "--tx-count",
            "50",
            "--days-since-last-tx",
            "4",
            "--holdings-usd",
            "150",
        ]
    )
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["active_on_base"] is True
    assert payload["tx_tiers_met"] == [10, 50]
    assert payload["holding_tiers_met"] == ["$1+", "$100+"]


def test_guild_check_requires_input():
    with pytest.raises(SystemExit):
        cli.main(["guild-check"])


def test_gas_command_uses_estimator(monkeypatch, capsys):
    class FakeEstimate:
        gas_limit = 21000
        l2_gas_price_wei = 6_000_000
        l2_execution_fee_wei = 21_000 * 6_000_000
        l1_data_fee_wei = 100
        operator_fee_wei = 0
        l1_method = "getL1FeeUpperBound"
        total_wei = 21_000 * 6_000_000 + 100

    class FakeClient:
        def __init__(self, network):
            self.network = type("N", (), {"name": "base", "chain_id": 8453})()

    monkeypatch.setattr(cli, "RpcClient", FakeClient)
    monkeypatch.setattr(cli, "estimate_fees", lambda client, gas_limit, unsigned_tx_size: FakeEstimate())
    assert cli.main(["gas", "--network", "base", "--gas-limit", "21000"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["chain_id"] == 8453
    assert payload["l1_method"] == "getL1FeeUpperBound"
    assert payload["total_wei"] == FakeEstimate.total_wei


def test_unknown_network_returns_error(capsys):
    assert cli.main(["gas", "--network", "ethereum"]) == 1
    assert "unknown network" in capsys.readouterr().err
