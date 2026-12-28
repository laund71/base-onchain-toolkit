from decimal import Decimal
import json

import pytest

from base_toolkit.guild import check_address, evaluate_guild
from base_toolkit.rpc import RpcClient

OWNER = "0x5810557e386229a169c330e99a032952f468dc49"


def test_active_and_tx_tiers():
    result = evaluate_guild(tx_count=50, days_since_last_tx=3, holdings_usd="150")
    assert result.active_on_base is True
    assert result.tx_tiers_met == (10, 50)
    assert result.next_tx_tier == 100
    assert result.holding_tiers_met == ("$1+", "$100+")
    assert result.next_holding_tier_usd == Decimal("1000")


def test_inactive_when_last_tx_is_older_than_30_days():
    result = evaluate_guild(tx_count=12, days_since_last_tx=31, holdings_usd=0)
    assert result.active_on_base is False
    assert result.tx_tiers_met == (10,)
    assert result.holding_tiers_met == ()
    assert result.next_holding_tier_usd == Decimal("1")


def test_zero_transactions_is_not_active():
    result = evaluate_guild(tx_count=0, days_since_last_tx=0)
    assert result.active_on_base is False
    assert result.tx_tiers_met == ()
    assert result.next_tx_tier == 10


def test_unknown_activity_and_holdings():
    result = evaluate_guild(tx_count=1000)
    assert result.active_on_base is None
    assert result.tx_tiers_met == (10, 50, 100, 1000)
    assert result.next_tx_tier is None
    assert result.holdings_usd is None
    assert result.holding_tiers_met == ()


def test_thousand_dollar_holding_tier():
    result = evaluate_guild(tx_count=1, days_since_last_tx=30, holdings_usd=Decimal("1000"))
    assert result.active_on_base is True
    assert result.holding_tiers_met == ("$1+", "$100+", "$1,000+")
    assert result.next_holding_tier_usd is None


def test_rejects_negative_inputs():
    with pytest.raises(ValueError):
        evaluate_guild(-1)
    with pytest.raises(ValueError):
        evaluate_guild(1, days_since_last_tx=-2)
    with pytest.raises(ValueError):
        evaluate_guild(1, holdings_usd=-1)


def test_check_address_reads_nonce_and_balances():
    def handler_transport(url, payload, timeout):
        body = json.loads(payload.decode())
        if body["method"] == "eth_getTransactionCount":
            result = hex(12)
        elif body["method"] == "eth_getBalance":
            result = hex(10**17)  # 0.1 ETH
        elif body["method"] == "eth_call":
            result = "0x" + format(50_000_000, "064x")  # 50 USDC
        else:
            raise AssertionError(body["method"])
        return json.dumps({"jsonrpc": "2.0", "id": body["id"], "result": result}).encode()

    client = RpcClient("base", rpc_urls=["https://rpc.example"], transport=handler_transport)
    result = check_address(
        client,
        OWNER,
        days_since_last_tx=2,
        eth_price_usd=2000,
    )
    # 0.1 * 2000 + 50 = 250
    assert result.tx_count == 12
    assert result.active_on_base is True
    assert result.tx_tiers_met == (10,)
    assert result.holdings_usd == Decimal("250")
    assert result.holding_tiers_met == ("$1+", "$100+")
