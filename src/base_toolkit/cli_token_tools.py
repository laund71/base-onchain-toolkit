"""CLI commands for token units, batched calls, typed data, and SIWE messages."""

from __future__ import annotations

import argparse
import json
import re
import sys
from typing import Any, Callable

from base_toolkit import defi, eip712, multicall, siwe, units

COMMANDS = {"units", "multicall", "eip712-hash", "siwe-parse", "erc20-meta", "pair-reserves"}


def register(add: Callable[..., argparse.ArgumentParser]) -> None:
    """Register commands using the extension CLI's parser factory."""
    p = add("units", "Convert token amounts and base units offline")
    p.add_argument("--decimals", type=int, required=True, help="Token decimals, from 0 to 77")
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--amount", help="Decimal token amount to convert to base units")
    group.add_argument("--base-units", help="Integer base units to convert to a decimal amount")
    p.add_argument("--symbol", help="Optional token symbol to append to formatted output")

    p = add("multicall", "Encode or decode Multicall3 aggregate3 data offline")
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument(
        "--encode",
        metavar="JSON",
        help="JSON array of objects with target, call_data, and optional allow_failure",
    )
    group.add_argument("--decode", metavar="HEX", help="Decode aggregate3 return data")
    group.add_argument("--decode-call", metavar="HEX", help="Decode aggregate3 calldata")

    p = add("eip712-hash", "Hash EIP-712 typed data offline")
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--data", help="Typed data as a JSON object")
    group.add_argument("--file", help="Read typed data JSON from a file, or - for stdin")

    p = add("siwe-parse", "Parse an EIP-4361 Sign-In with Ethereum message offline")
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--message", help="SIWE message text")
    group.add_argument("--file", help="Read the SIWE message from a file, or - for stdin")
    p.add_argument("--require-base", action="store_true", help="Fail unless the chain is Base Mainnet or Base Sepolia")

    p = add("erc20-meta", "Read ERC-20 metadata and total supply", network=True)
    p.add_argument("--contract", required=True)
    p.add_argument("--block", default="latest")

    p = add("pair-reserves", "Read Uniswap V2-style pair tokens and reserves", network=True)
    p.add_argument("--pair", required=True)
    p.add_argument("--block", default="latest")


def _file(path: str) -> str:
    if path == "-":
        return sys.stdin.read()
    try:
        with open(path, "r", encoding="utf-8", newline="") as handle:
            return handle.read()
    except OSError as exc:
        raise ValueError(f"cannot read {path}: {exc.strerror or exc}") from exc


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key {key!r}")
        result[key] = value
    return result


def run(args: argparse.Namespace, client_factory: Callable[..., Any]) -> Any:
    """Run a registered command and return its JSON-serializable result."""
    command = args.command
    if command == "units":
        if args.amount is not None:
            base = units.to_base_units(args.amount, args.decimals)
        else:
            if not re.fullmatch(r"[0-9]+", args.base_units):
                raise ValueError("--base-units must be a non-negative integer")
            base = int(args.base_units)
        return {
            "base_units": base,
            "decimals": args.decimals,
            "amount": units.format_units(base, args.decimals, strip_zeros=True),
            "formatted": units.format_units(base, args.decimals, args.symbol, group=True),
        }
    if command == "multicall":
        if args.encode is not None:
            calls = json.loads(args.encode, object_pairs_hook=_unique_object)
            if not isinstance(calls, list) or not all(isinstance(call, dict) for call in calls):
                raise ValueError("--encode must be a JSON array of call objects")
            return {"to": multicall.MULTICALL3_ADDRESS, "data": multicall.encode_aggregate3(calls)}
        if args.decode is not None:
            return {"results": multicall.decode_aggregate3(args.decode)}
        return {"calls": multicall.decode_aggregate3_call(args.decode_call)}
    if command == "eip712-hash":
        text = args.data if args.data is not None else _file(args.file)
        try:
            typed = json.loads(text, object_pairs_hook=_unique_object)
            digest = eip712.hash_typed_data(typed)
            domain_hash = eip712.domain_separator(typed["domain"], typed["types"])
            message_hash = eip712.hash_struct(typed["primaryType"], typed["message"], typed["types"])
        except RecursionError as exc:
            raise ValueError("typed data is nested too deeply") from exc
        return {
            "domain_separator": domain_hash,
            "message_hash": message_hash,
            "digest": digest,
        }
    if command == "siwe-parse":
        text = args.message if args.message is not None else _file(args.file)
        message = siwe.parse_siwe(text)
        if args.require_base:
            siwe.require_base_chain(message)
        return dict(message.to_dict(), is_base_chain=siwe.is_base_chain(message))
    if command == "erc20-meta":
        client = client_factory(args.network)
        return dict(defi.get_token_metadata(client, args.contract, args.block).to_dict(), network=client.network.name)
    if command == "pair-reserves":
        client = client_factory(args.network)
        return dict(defi.get_pair_reserves(client, args.pair, args.block).to_dict(), network=client.network.name)
    raise ValueError(f"unknown command {command}")
