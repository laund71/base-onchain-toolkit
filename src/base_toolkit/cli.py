"""Command-line interface for base-onchain-toolkit."""

from __future__ import annotations

import argparse
import json
import sys
from decimal import Decimal
from typing import Sequence

from base_toolkit.basenames import resolve_basename, reverse_basename
from base_toolkit.blocks import get_block, get_receipt, get_transaction
from base_toolkit import cli_extensions
from base_toolkit.checksum import checksum_matches_or_unchecksummed, to_checksum_address
from base_toolkit.eas import get_attestation, get_schema, is_attestation_valid
from base_toolkit.gas import estimate_fees
from base_toolkit.guild import check_address, evaluate_guild
from base_toolkit.networks import get_network, list_networks
from base_toolkit.nfts import get_collection_name, get_nft_balance, get_nft_owner, get_token_uri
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

    checksum = sub.add_parser("checksum", help="Print the EIP-55 checksum form of an address")
    checksum.add_argument("--address", required=True)

    block = sub.add_parser("block", help="Read a block header summary")
    block.add_argument("--network", default="base")
    block.add_argument("--block", default="latest", help="Block number or tag")

    tx = sub.add_parser("tx", help="Read a transaction by hash")
    tx.add_argument("--network", default="base")
    tx.add_argument("--hash", required=True)

    receipt = sub.add_parser("receipt", help="Read a transaction receipt by hash")
    receipt.add_argument("--network", default="base")
    receipt.add_argument("--hash", required=True)

    basename = sub.add_parser("basename", help="Resolve a Basename or reverse-lookup an address")
    basename.add_argument("--network", default="base")
    basename.add_argument("--name", help="Basename such as alice.base.eth")
    basename.add_argument("--address", help="Address for reverse resolution")

    attestation = sub.add_parser("attestation", help="Read an EAS attestation or schema by uid")
    attestation.add_argument("--network", default="base")
    attestation.add_argument("--uid", required=True)
    attestation.add_argument("--schema", action="store_true", help="Read the schema registry instead of EAS")

    nft = sub.add_parser("nft", help="Read ERC-721 balance, owner, or token URI")
    nft.add_argument("--network", default="base")
    nft.add_argument("--contract", required=True)
    nft.add_argument("--owner", help="Owner address for balanceOf")
    nft.add_argument("--token-id", type=int, help="Token id for ownerOf and tokenURI")
    cli_extensions.register(sub)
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


def _print_checksum(args: argparse.Namespace) -> int:
    checksum = to_checksum_address(args.address)
    print(
        json.dumps(
            {
                "address": checksum,
                "input_accepted": checksum_matches_or_unchecksummed(args.address),
            },
            indent=2,
        )
    )
    return 0


def _block_arg(value: str) -> str | int:
    if value.isdigit():
        return int(value)
    return value


def _print_block(args: argparse.Namespace) -> int:
    client = RpcClient(args.network)
    block = get_block(client, _block_arg(args.block))
    print(
        json.dumps(
            {
                "network": client.network.name,
                "number": block.number,
                "hash": block.hash,
                "timestamp": block.timestamp,
                "gas_used": block.gas_used,
                "gas_limit": block.gas_limit,
                "base_fee_per_gas": block.base_fee_per_gas,
                "transaction_count": block.transaction_count,
            },
            indent=2,
        )
    )
    return 0


def _print_tx(args: argparse.Namespace) -> int:
    client = RpcClient(args.network)
    tx = get_transaction(client, args.hash)
    print(
        json.dumps(
            {
                "network": client.network.name,
                "hash": tx.hash,
                "block_number": tx.block_number,
                "from": tx.from_address,
                "to": tx.to_address,
                "value_wei": tx.value_wei,
                "nonce": tx.nonce,
                "gas": tx.gas,
                "input_size": tx.input_size,
            },
            indent=2,
        )
    )
    return 0


def _print_receipt(args: argparse.Namespace) -> int:
    client = RpcClient(args.network)
    receipt = get_receipt(client, args.hash)
    print(
        json.dumps(
            {
                "network": client.network.name,
                "transaction_hash": receipt.transaction_hash,
                "block_number": receipt.block_number,
                "status": receipt.status,
                "succeeded": receipt.succeeded,
                "gas_used": receipt.gas_used,
                "effective_gas_price": receipt.effective_gas_price,
                "l1_fee": receipt.l1_fee,
                "contract_address": receipt.contract_address,
                "log_count": receipt.log_count,
            },
            indent=2,
        )
    )
    return 0


def _print_basename(args: argparse.Namespace) -> int:
    if bool(args.name) == bool(args.address):
        raise ValueError("basename needs exactly one of --name or --address")
    client = RpcClient(args.network)
    if args.name:
        result = resolve_basename(client, args.name)
        payload = {
            "network": client.network.name,
            "name": result.name,
            "node": result.node,
            "resolver": result.resolver,
            "address": result.address,
        }
    else:
        payload = {
            "network": client.network.name,
            "address": args.address,
            "name": reverse_basename(client, args.address),
        }
    print(json.dumps(payload, indent=2))
    return 0


def _print_attestation(args: argparse.Namespace) -> int:
    client = RpcClient(args.network)
    if args.schema:
        schema = get_schema(client, args.uid)
        payload = None if schema is None else {
            "uid": schema.uid,
            "resolver": schema.resolver,
            "revocable": schema.revocable,
            "schema": schema.schema,
        }
    else:
        attestation = get_attestation(client, args.uid)
        payload = None if attestation is None else {
            "uid": attestation.uid,
            "schema": attestation.schema,
            "time": attestation.time,
            "expiration_time": attestation.expiration_time,
            "revocation_time": attestation.revocation_time,
            "revoked": attestation.revoked,
            "ref_uid": attestation.ref_uid,
            "recipient": attestation.recipient,
            "attester": attestation.attester,
            "revocable": attestation.revocable,
            "data": "0x" + attestation.data.hex(),
            "valid": is_attestation_valid(client, args.uid),
        }
    print(json.dumps({"network": client.network.name, "result": payload}, indent=2))
    return 0


def _print_nft(args: argparse.Namespace) -> int:
    if args.owner is None and args.token_id is None:
        raise ValueError("nft needs --owner, --token-id, or both")
    client = RpcClient(args.network)
    payload: dict = {
        "network": client.network.name,
        "contract": args.contract,
        "collection": get_collection_name(client, args.contract),
    }
    if args.owner is not None:
        payload["owner"] = args.owner
        payload["balance"] = get_nft_balance(client, args.contract, args.owner)
    if args.token_id is not None:
        payload["token_id"] = args.token_id
        payload["token_owner"] = get_nft_owner(client, args.contract, args.token_id)
        payload["token_uri"] = get_token_uri(client, args.contract, args.token_id)
    print(json.dumps(payload, indent=2))
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command in cli_extensions.COMMANDS:
            return cli_extensions.run(args)
        if args.command == "networks":
            return _print_networks()
        if args.command == "gas":
            get_network(args.network)
            return _print_gas(args)
        if args.command == "guild-check":
            get_network(args.network)
            return _print_guild(args)
        if args.command == "checksum":
            return _print_checksum(args)
        if args.command == "block":
            get_network(args.network)
            return _print_block(args)
        if args.command == "tx":
            get_network(args.network)
            return _print_tx(args)
        if args.command == "receipt":
            get_network(args.network)
            return _print_receipt(args)
        if args.command == "basename":
            get_network(args.network)
            return _print_basename(args)
        if args.command == "attestation":
            get_network(args.network)
            return _print_attestation(args)
        if args.command == "nft":
            get_network(args.network)
            return _print_nft(args)
    except (RpcError, KeyError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    parser.error(f"unknown command {args.command}")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
