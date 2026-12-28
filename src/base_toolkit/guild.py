"""Read-only evaluator for Base Guild Onchain thresholds.

This module does not claim roles, sign messages, or submit transactions.
It compares observed wallet metrics with the public Onchain role thresholds
used by https://guild.xyz/base/onchain:

- Active on Base: at least one transaction in the last 30 days
- Transaction tiers: 10, 50, 100, and 1,000 transactions
- Holding tiers: $1+, $100+, and $1,000+ in Base ETH or USDC

Transaction count from JSON-RPC is the outgoing nonce
(eth_getTransactionCount). That is a lower bound on total activity when a
wallet also receives transactions, so treat a miss as inconclusive rather
than proof that a Guild role is absent.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from base_toolkit.balances import get_erc20_balance, get_eth_balance
from base_toolkit.rpc import RpcClient

ACTIVE_WINDOW_DAYS = 30
TX_TIERS = (10, 50, 100, 1000)
HOLDING_TIERS_USD = (Decimal("1"), Decimal("100"), Decimal("1000"))


@dataclass(frozen=True)
class GuildCheck:
    active_on_base: bool | None
    tx_count: int
    tx_tiers_met: tuple[int, ...]
    next_tx_tier: int | None
    holdings_usd: Decimal | None
    holding_tiers_met: tuple[str, ...]
    next_holding_tier_usd: Decimal | None
    notes: tuple[str, ...]


def _holding_label(threshold: Decimal) -> str:
    if threshold == threshold.to_integral_value():
        return "$" + format(int(threshold), ",") + "+"
    return "$" + str(threshold) + "+"


def evaluate_guild(
    tx_count: int,
    days_since_last_tx: int | None = None,
    holdings_usd: Decimal | int | str | None = None,
) -> GuildCheck:
    """Evaluate Guild Onchain thresholds from already observed metrics."""
    if not isinstance(tx_count, int) or isinstance(tx_count, bool) or tx_count < 0:
        raise ValueError("tx_count must be a non-negative integer")
    if days_since_last_tx is not None and (
        not isinstance(days_since_last_tx, int)
        or isinstance(days_since_last_tx, bool)
        or days_since_last_tx < 0
    ):
        raise ValueError("days_since_last_tx must be a non-negative integer or None")

    notes: list[str] = []
    if days_since_last_tx is None:
        active: bool | None = None
        notes.append("Active on Base is unknown without days since the last transaction.")
    else:
        active = days_since_last_tx <= ACTIVE_WINDOW_DAYS and tx_count > 0

    met_tx = tuple(tier for tier in TX_TIERS if tx_count >= tier)
    next_tx = next((tier for tier in TX_TIERS if tx_count < tier), None)

    holdings: Decimal | None
    if holdings_usd is None:
        holdings = None
        met_holdings: tuple[str, ...] = ()
        next_holding = None
        notes.append("Holding tiers are unknown without a USD value for Base ETH and USDC.")
    else:
        holdings = Decimal(holdings_usd)
        if holdings < 0:
            raise ValueError("holdings_usd must be non-negative")
        met_holdings = tuple(
            _holding_label(tier) for tier in HOLDING_TIERS_USD if holdings >= tier
        )
        next_holding = next((tier for tier in HOLDING_TIERS_USD if holdings < tier), None)

    notes.append(
        "Outgoing nonce is a lower bound on transaction activity and is not a Guild verdict."
    )
    return GuildCheck(
        active_on_base=active,
        tx_count=tx_count,
        tx_tiers_met=met_tx,
        next_tx_tier=next_tx,
        holdings_usd=holdings,
        holding_tiers_met=met_holdings,
        next_holding_tier_usd=next_holding,
        notes=tuple(notes),
    )


def check_address(
    client: RpcClient,
    address: str,
    days_since_last_tx: int | None = None,
    eth_price_usd: Decimal | int | str | None = None,
    usdc_price_usd: Decimal | int | str = Decimal("1"),
) -> GuildCheck:
    """Read nonce and balances, then evaluate thresholds.

    USD holdings are computed only when eth_price_usd is provided. USDC is
    treated as $1 unless usdc_price_usd is overridden. No price is fetched
    from an external API.
    """
    tx_count = client.get_transaction_count(address)
    holdings: Decimal | None = None
    if eth_price_usd is not None:
        eth_wei = get_eth_balance(client, address)
        usdc_raw = get_erc20_balance(client, "USDC", address)
        eth_amount = Decimal(eth_wei) / Decimal(10**18)
        usdc_amount = Decimal(usdc_raw) / Decimal(10**6)
        holdings = eth_amount * Decimal(eth_price_usd) + usdc_amount * Decimal(usdc_price_usd)
    return evaluate_guild(tx_count, days_since_last_tx, holdings)
