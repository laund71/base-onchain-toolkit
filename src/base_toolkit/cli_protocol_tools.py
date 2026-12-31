"""CLI commands for vaults, price feeds, L1Block, Merkle proofs, and permits."""

from __future__ import annotations

import argparse
import json
from typing import Any, Callable

from base_toolkit import feeds, l1block, merkle, permit, vaults
from base_toolkit.rpc import RpcClient

COMMANDS = {
    "vault",
    "vault-quote",
    "price-feed",
    "l1-block",
    "merkle-verify",
    "permit-hash",
    "permit-nonce",
}


def register(add: Callable[..., argparse.ArgumentParser]) -> None:
    p = add("vault", "Read ERC-4626 vault asset, totals, and share decimals", network=True)
    p.add_argument("--vault", required=True)
    p.add_argument("--block", default="latest")

    p = add("vault-quote", "Quote ERC-4626 share and asset conversions", network=True)
    p.add_argument("--vault", required=True)
    p.add_argument("--block", default="latest")
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--assets", type=int, help="Asset amount for convertToShares and previewDeposit")
    group.add_argument("--shares", type=int, help="Share amount for convertToAssets and previewRedeem")
    p.add_argument("--receiver", help="Optional receiver for maxDeposit")

    p = add("price-feed", "Read a Chainlink aggregator latest round", network=True)
    p.add_argument("--feed", required=True)
    p.add_argument("--block", default="latest")
    p.add_argument("--now", type=int, help="Unix timestamp used with --max-age")
    p.add_argument("--max-age", type=int, help="Mark the feed stale after this many seconds")

    p = add("l1-block", "Read Base L1Block predeploy attributes", network=True)
    p.add_argument("--block", default="latest")

    p = add("merkle-verify", "Verify an OpenZeppelin sorted-pair Merkle proof offline")
    p.add_argument("--leaf", required=True, help="32-byte leaf as 0x hex")
    p.add_argument("--root", required=True, help="32-byte root as 0x hex")
    p.add_argument("--proof", default="[]", help="JSON array of 32-byte sibling nodes")

    p = add("permit-hash", "Hash ERC-2612 permit typed data offline")
    p.add_argument("--token-name", required=True)
    p.add_argument("--version", default="1")
    p.add_argument("--chain-id", type=int, required=True)
    p.add_argument("--token", required=True)
    p.add_argument("--owner", required=True)
    p.add_argument("--spender", required=True)
    p.add_argument("--value", type=int, required=True)
    p.add_argument("--nonce", type=int, required=True)
    p.add_argument("--deadline", type=int, required=True)

    p = add("permit-nonce", "Read an ERC-2612 nonce and domain separator", network=True)
    p.add_argument("--token", required=True)
    p.add_argument("--owner", required=True)
    p.add_argument("--block", default="latest")


def run(args: argparse.Namespace, client_factory: Callable[..., RpcClient] = RpcClient) -> Any:
    command = args.command
    if command == "vault":
        client = client_factory(args.network)
        return dict(vaults.get_vault_state(client, args.vault, args.block).to_dict(), network=client.network.name)
    if command == "vault-quote":
        client = client_factory(args.network)
        payload: dict[str, Any] = {"network": client.network.name, "vault": args.vault}
        if args.assets is not None:
            payload["assets"] = args.assets
            payload["convert_to_shares"] = vaults.convert_to_shares(client, args.vault, args.assets, args.block)
            payload["preview_deposit"] = vaults.preview_deposit(client, args.vault, args.assets, args.block)
        else:
            payload["shares"] = args.shares
            payload["convert_to_assets"] = vaults.convert_to_assets(client, args.vault, args.shares, args.block)
            payload["preview_redeem"] = vaults.preview_redeem(client, args.vault, args.shares, args.block)
        if args.receiver:
            payload["max_deposit"] = vaults.max_deposit(client, args.vault, args.receiver, args.block)
        return payload
    if command == "price-feed":
        if (args.now is None) != (args.max_age is None):
            raise ValueError("--now and --max-age must be used together")
        client = client_factory(args.network)
        feed = feeds.get_price_feed(client, args.feed, args.block)
        payload = dict(feed.to_dict(), network=client.network.name)
        if args.now is not None:
            payload["stale"] = feeds.is_stale(feed, args.now, args.max_age)
        return payload
    if command == "l1-block":
        client = client_factory(args.network)
        return dict(l1block.get_l1_block_attributes(client, args.block).to_dict(), network=client.network.name)
    if command == "merkle-verify":
        try:
            proof = json.loads(args.proof)
        except json.JSONDecodeError as exc:
            raise ValueError("--proof must be a JSON array of 32-byte hex nodes") from exc
        if not isinstance(proof, list):
            raise ValueError("--proof must be a JSON array of 32-byte hex nodes")
        root = merkle.process_proof(args.leaf, proof)
        return {
            "valid": merkle.verify_proof(args.leaf, proof, args.root),
            "computed_root": "0x" + root.hex(),
        }
    if command == "permit-hash":
        typed = permit.build_permit_typed_data(
            token_name=args.token_name,
            version=args.version,
            chain_id=args.chain_id,
            verifying_contract=args.token,
            owner=args.owner,
            spender=args.spender,
            value=args.value,
            nonce=args.nonce,
            deadline=args.deadline,
        )
        digest = permit.hash_permit(
            token_name=args.token_name,
            version=args.version,
            chain_id=args.chain_id,
            verifying_contract=args.token,
            owner=args.owner,
            spender=args.spender,
            value=args.value,
            nonce=args.nonce,
            deadline=args.deadline,
        )
        return {"digest": "0x" + digest.hex(), "typed_data": typed}
    if command == "permit-nonce":
        client = client_factory(args.network)
        record = permit.get_permit_nonce(client, args.token, args.owner, args.block)
        return {
            "network": client.network.name,
            "token": record.token,
            "owner": record.owner,
            "nonce": record.nonce,
            "domain_separator": record.domain_separator,
        }
    raise ValueError(f"unknown command {command}")
