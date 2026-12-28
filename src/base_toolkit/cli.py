"""Command-line interface for base-onchain-toolkit."""

from __future__ import annotations

import argparse
import json
import sys
from decimal import Decimal
from typing import Sequence

from base_toolkit.gas import estimate_fees
from base_toolkit.guild import check_address, evaluate_guild
from base_toolkit.networks import get_network, list_networks
from base_toolkit.rpc import RpcClient, RpcError, wei_to_eth, wei_to_gwei


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="base-toolkit",
        description="Read-only helpers for Base Mainnet and Base Sepolia.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("networks", help="List Base Mainnet and Base Sepolia metadata")

    gas = sub.add_parser("gas", help="Estimate L2 execution and L1 data fees")
    gas.add_argument("--network", default="base", help="base or base-sepolia")
    gas.add_argument("--gas-limit", type=int, default=21000)
    gas.add_argument("--tx-size", type=int, default=110, help="Unsigned transaction size in bytes")

    guild = sub.add_parser("guild-check", help="Evaluate Base Guild Onchain thresholds")
    guild.add_argument("--network", default="base", help="base or base-sepolia")
    guild.add_argument("--address", help="Optional address to read nonce and balances from")
    guild.add_argument("--tx-count", type=int, help="Observed transaction count")
    guild.add_argument("--days-since-last-tx", type=int)
    guild.add_argument("--holdings-usd", help="Observed USD holdings")
    guild.add_argument("--eth-price-usd", help="ETH price used only with --address")
    return parser


def _print_networks() -> int:
    rows = []
    for network in list_networks():
        rows.append(
            {
                "name": network.name,
                "chain_id": network.chain_id,
                "rpc_urls": list(network.rpc_urls),
                "explorer_url": network.explorer_url,
                "predeploys": dict(network.predeploys),
                "tokens": dict(network.tokens),
            }
        )
    print(json.dumps(rows, indent=2))
    return 0


def _print_gas(args: argparse.Namespace) -> int:
    client = RpcClient(args.network)
    estimate = estimate_fees(client, gas_limit=args.gas_limit, unsigned_tx_size=args.tx_size)
    payload = {
        "network": client.network.name,
        "chain_id": client.network.chain_id,
        "gas_limit": estimate.gas_limit,
        "l2_gas_price_wei": estimate.l2_gas_price_wei,
        "l2_gas_price_gwei": str(wei_to_gwei(estimate.l2_gas_price_wei)),
        "l2_execution_fee_wei": estimate.l2_execution_fee_wei,
        "l1_data_fee_wei": estimate.l1_data_fee_wei,
        "l1_method": estimate.l1_method,
        "operator_fee_wei": estimate.operator_fee_wei,
        "total_wei": estimate.total_wei,
        "total_eth": str(wei_to_eth(estimate.total_wei)),
    }
    print(json.dumps(payload, indent=2))
    return 0


def _guild_payload(result) -> dict:
    return {
        "active_on_base": result.active_on_base,
        "tx_count": result.tx_count,
        "tx_tiers_met": list(result.tx_tiers_met),
        "next_tx_tier": result.next_tx_tier,
        "holdings_usd": None if result.holdings_usd is None else str(result.holdings_usd),
        "holding_tiers_met": list(result.holding_tiers_met),
        "next_holding_tier_usd": (
            None if result.next_holding_tier_usd is None else str(result.next_holding_tier_usd)
        ),
        "notes": list(result.notes),
    }


def _print_guild(args: argparse.Namespace) -> int:
    if args.address:
        client = RpcClient(args.network)
        result = check_address(
            client,
            args.address,
            days_since_last_tx=args.days_since_last_tx,
            eth_price_usd=args.eth_price_usd,
        )
    else:
        if args.tx_count is None:
            raise SystemExit("guild-check needs --tx-count or --address")
        result = evaluate_guild(
            tx_count=args.tx_count,
            days_since_last_tx=args.days_since_last_tx,
            holdings_usd=args.holdings_usd,
        )
    print(json.dumps(_guild_payload(result), indent=2))
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "networks":
            return _print_networks()
        if args.command == "gas":
            get_network(args.network)
            return _print_gas(args)
        if args.command == "guild-check":
            get_network(args.network)
            return _print_guild(args)
    except (RpcError, KeyError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    parser.error(f"unknown command {args.command}")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
