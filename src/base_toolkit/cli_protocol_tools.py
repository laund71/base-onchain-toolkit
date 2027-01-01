"""CLI commands for vaults, price feeds, L1Block, Merkle proofs, permits, and later protocol reads."""

from __future__ import annotations

import argparse
import json
from typing import Any, Callable

from base_toolkit import access, domains, erc1271, feeds, l1block, merkle, messages, permit, pools, royalties, vaults
from base_toolkit.rpc import RpcClient

COMMANDS = {
    "vault",
    "vault-quote",
    "price-feed",
    "l1-block",
    "merkle-verify",
    "permit-hash",
    "permit-nonce",
    "personal-hash",
    "royalty",
    "v3-pool",
    "eip712-domain",
    "erc1271",
    "contract-owner",
    "has-role",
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

    p = add("personal-hash", "Hash an EIP-191 personal signed message offline")
    p.add_argument("--message", required=True, help="UTF-8 message text")

    p = add("royalty", "Read ERC-2981 royalty info for a token sale", network=True)
    p.add_argument("--contract", required=True)
    p.add_argument("--token-id", type=int, required=True)
    p.add_argument("--sale-price", type=int, required=True)
    p.add_argument("--block", default="latest")
    p.add_argument("--check-interface", action="store_true", help="Also read supportsInterface for ERC-2981")

    p = add("v3-pool", "Read Uniswap V3 style pool slot0, liquidity, and price", network=True)
    p.add_argument("--pool", required=True)
    p.add_argument("--block", default="latest")

    p = add("eip712-domain", "Read an ERC-5267 EIP-712 domain", network=True)
    p.add_argument("--contract", required=True)
    p.add_argument("--block", default="latest")

    p = add("erc1271", "Check an ERC-1271 contract signature", network=True)
    p.add_argument("--contract", required=True)
    p.add_argument("--hash", required=True, help="32-byte digest as 0x hex")
    p.add_argument("--signature", required=True, help="Signature bytes as 0x hex")
    p.add_argument("--block", default="latest")

    p = add("contract-owner", "Read Ownable owner()", network=True)
    p.add_argument("--contract", required=True)
    p.add_argument("--block", default="latest")

    p = add("has-role", "Read AccessControl hasRole and role admin", network=True)
    p.add_argument("--contract", required=True)
    p.add_argument("--role", required=True, help="Role name or 32-byte role id")
    p.add_argument("--account", required=True)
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
    if command == "personal-hash":
        payload = messages.personal_message_bytes(args.message)
        return {
            "message": args.message,
            "payload": "0x" + payload.hex(),
            "digest": messages.hash_personal_message_hex(args.message),
        }
    if command == "royalty":
        client = client_factory(args.network)
        info = royalties.get_royalty_info(client, args.contract, args.token_id, args.sale_price, args.block)
        payload = dict(info.to_dict(), network=client.network.name)
        if args.check_interface:
            payload["supports_erc2981"] = royalties.supports_erc2981(client, args.contract, args.block)
        return payload
    if command == "v3-pool":
        client = client_factory(args.network)
        return dict(pools.get_v3_pool_state(client, args.pool, args.block).to_dict(), network=client.network.name)
    if command == "eip712-domain":
        client = client_factory(args.network)
        return dict(domains.get_eip712_domain(client, args.contract, args.block).to_dict(), network=client.network.name)
    if command == "erc1271":
        client = client_factory(args.network)
        result = erc1271.check_contract_signature(client, args.contract, args.hash, args.signature, args.block)
        return dict(result.to_dict(), network=client.network.name)
    if command == "contract-owner":
        client = client_factory(args.network)
        return {
            "network": client.network.name,
            "contract": args.contract,
            "owner": access.get_owner(client, args.contract, args.block),
        }
    if command == "has-role":
        client = client_factory(args.network)
        return {
            "network": client.network.name,
            "contract": args.contract,
            "role": access.role_id(args.role),
            "account": args.account,
            "has_role": access.has_role(client, args.contract, args.role, args.account, args.block),
            "role_admin": access.get_role_admin(client, args.contract, args.role, args.block),
        }
    raise ValueError(f"unknown command {command}")
