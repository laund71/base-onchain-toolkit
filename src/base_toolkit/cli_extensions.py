"""Additional read-only and offline command-line commands."""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict, is_dataclass
from typing import Any

from base_toolkit import cli_protocol_tools, cli_records_tools, cli_token_tools, codec, contracts, erc1155, events, fee_history, rlp, transactions
from base_toolkit.rpc import RpcClient


def _json_default(value: Any) -> Any:
    if is_dataclass(value) and not isinstance(value, type):
        return asdict(value)
    if isinstance(value, bytes):
        return "0x" + value.hex()
    raise TypeError(f"cannot serialize {type(value).__name__}")


def _json_arguments(text: str, types: tuple[str, ...] | list[str]) -> list[Any]:
    """Convert JSON CLI arguments to ABI values.

    Byte values are represented as 0x-prefixed hex strings.
    """
    values = json.loads(text)
    if not isinstance(values, list):
        raise ValueError("--values must be a JSON array")
    if len(values) != len(types):
        raise ValueError(f"expected {len(types)} ABI values, got {len(values)}")
    return [_convert(codec._type(kind), value) for kind, value in zip(types, values)]


def _convert(kind: Any, value: Any) -> Any:
    if kind.kind in {"bytes", "fixedbytes"}:
        return codec.hex_to_bytes(value)
    if kind.kind in {"array", "fixed"}:
        if not isinstance(value, list):
            raise ValueError(f"{kind.canonical} requires a JSON array")
        return [_convert(kind.elements[0], item) for item in value]
    if kind.kind == "tuple":
        if not isinstance(value, list) or len(value) != len(kind.elements):
            raise ValueError(f"{kind.canonical} requires a JSON array with matching elements")
        return tuple(_convert(child, item) for child, item in zip(kind.elements, value))
    return value


def _rlp_json(value: Any) -> Any:
    if isinstance(value, bytes):
        return "0x" + value.hex()
    return [_rlp_json(item) for item in value]


COMMANDS = {
    "abi-encode",
    "abi-decode",
    "decode-revert",
    "decode-raw-tx",
    "decode-rlp",
    "erc1155",
    "logs",
    "receipt-logs",
    "contract",
    "create-address",
    "chain-check",
    "fee-history",
} | cli_token_tools.COMMANDS | cli_protocol_tools.COMMANDS | cli_records_tools.COMMANDS


def register(sub: Any) -> None:
    def add(name: str, help_text: str, network: bool = False) -> argparse.ArgumentParser:
        parser = sub.add_parser(name, help=help_text)
        if network:
            parser.add_argument("--network", default="base")
        return parser

    p = add("abi-encode", "Encode function calldata offline")
    p.add_argument("--signature", required=True, help="Function signature, for example transfer(address,uint256)")
    p.add_argument("--values", default="[]", help="JSON array; bytes are 0x-prefixed hex strings")

    p = add("abi-decode", "Decode ABI data or function calldata offline")
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--signature", help="Function signature to decode as calldata")
    group.add_argument("--types", help="JSON array of ABI types")
    p.add_argument("--data", required=True)

    p = add("decode-revert", "Decode Solidity revert data offline")
    p.add_argument("--data", required=True)

    p = add("decode-raw-tx", "Decode a serialized transaction offline")
    p.add_argument("--data", required=True)

    p = add("decode-rlp", "Decode RLP data offline")
    p.add_argument("--data", required=True)

    p = add("erc1155", "Read ERC-1155 balances", network=True)
    p.add_argument("--contract", required=True)
    p.add_argument("--owner", required=True)
    p.add_argument("--token-id", type=int, action="append", required=True, dest="token_ids")
    p.add_argument("--block", default="latest")
    p.add_argument("--uri", action="store_true", help="Also read metadata URIs")

    p = add("logs", "Query and decode event logs", network=True)
    p.add_argument("--from-block", required=True)
    p.add_argument("--to-block", default="latest")
    p.add_argument("--address", action="append", help="Contract address; repeat to match several")
    p.add_argument("--event", action="append", help="Event signature to filter and decode; repeat for several")
    p.add_argument("--chunk-size", type=int, default=2000)

    p = add("receipt-logs", "Decode logs in a transaction receipt", network=True)
    p.add_argument("--hash", required=True)
    p.add_argument("--event", action="append", help="Custom event signature; repeat for several")

    p = add("contract", "Inspect contract bytecode and common proxy patterns", network=True)
    p.add_argument("--address", required=True)
    p.add_argument("--block", default="latest")

    p = add("create-address", "Derive a CREATE or CREATE2 address offline")
    p.add_argument("--sender", required=True)
    p.add_argument("--nonce", type=int)
    p.add_argument("--salt")
    p.add_argument("--init-code")

    p = add("chain-check", "Verify the RPC chain id", network=True)
    p.add_argument("--client-version", action="store_true")

    p = add("fee-history", "Read base fee and priority fee history", network=True)
    p.add_argument("--count", type=int, default=5)
    p.add_argument("--block", default="latest")
    p.add_argument(
        "--percentiles",
        default="10,50,90",
        help="Comma-separated ascending percentiles; empty string disables rewards",
    )
    cli_token_tools.register(add)
    cli_protocol_tools.register(add)
    cli_records_tools.register(add)


def run(args: argparse.Namespace) -> int:
    command = args.command
    result: Any

    if command in cli_token_tools.COMMANDS:
        result = cli_token_tools.run(args, RpcClient)
        print(json.dumps(result, indent=2, default=_json_default))
        return 0

    if command in cli_protocol_tools.COMMANDS:
        result = cli_protocol_tools.run(args, RpcClient)
        print(json.dumps(result, indent=2, default=_json_default))
        return 0

    if command in cli_records_tools.COMMANDS:
        result = cli_records_tools.run(args, RpcClient)
        print(json.dumps(result, indent=2, default=_json_default))
        return 0

    if command == "abi-encode":
        _, types = codec.split_signature(args.signature)
        values = _json_arguments(args.values, types)
        result = {
            "signature": codec.canonical_signature(args.signature),
            "selector": codec.function_selector(args.signature),
            "data": codec.encode_call(args.signature, values),
        }
    elif command == "abi-decode":
        if args.signature is not None:
            result = codec.decode_call(args.signature, args.data)
        else:
            types_raw = json.loads(args.types)
            if not isinstance(types_raw, list) or not all(isinstance(item, str) for item in types_raw):
                raise ValueError("--types must be a JSON array of type strings")
            result = codec.decode(types_raw, args.data)
        result = {"values": result}
    elif command == "decode-revert":
        result = codec.decode_revert(args.data)
    elif command == "decode-raw-tx":
        result = transactions.decode_raw_transaction(args.data)
    elif command == "decode-rlp":
        result = {"value": _rlp_json(rlp.decode_rlp(codec.hex_to_bytes(args.data)))}
    elif command == "create-address":
        if args.nonce is not None:
            if args.salt is not None or args.init_code is not None:
                raise ValueError("use either --nonce or both --salt and --init-code")
            result = {"address": contracts.create_address(args.sender, args.nonce)}
        else:
            if args.salt is None or args.init_code is None:
                raise ValueError("use either --nonce or both --salt and --init-code")
            result = {"address": contracts.create2_address(args.sender, args.salt, args.init_code)}
    elif command == "erc1155":
        client = RpcClient(args.network)
        balances = erc1155.get_multi_token_balances(
            client, args.contract, args.owner, args.token_ids, block=args.block
        )
        result = []
        for token_id, balance in zip(args.token_ids, balances):
            entry: dict[str, Any] = {"token_id": token_id, "balance": balance}
            if args.uri:
                entry["uri"] = erc1155.get_multi_token_uri(client, args.contract, token_id, block=args.block)
            result.append(entry)
    elif command in {"logs", "receipt-logs"}:
        definitions = tuple(events.EventDefinition(item) for item in args.event) if args.event else events.STANDARD_EVENTS
        # Validate source filters before constructing or using a network client.
        anonymous = [definition for definition in definitions if definition.anonymous]
        named = [definition.topic for definition in definitions if not definition.anonymous]
        topics = [named] if args.event and not anonymous else None
        client = RpcClient(args.network)
        if command == "receipt-logs":
            result = events.get_receipt_logs(client, args.hash, definitions)
        else:
            logs = events.get_logs(
                client,
                args.from_block,
                args.to_block,
                address=args.address,
                topics=topics,
                chunk_size=args.chunk_size,
                definitions=definitions,
            )
            result = [log for log in logs if log.event is not None] if args.event else logs
    elif command == "contract":
        result = contracts.inspect_contract(RpcClient(args.network), args.address, args.block)
    elif command == "chain-check":
        check = fee_history.check_chain(RpcClient(args.network), include_client_version=args.client_version)
        result = dict(asdict(check), matches=check.matches)
    elif command == "fee-history":
        percentiles = [float(item.strip()) for item in args.percentiles.split(",")] if args.percentiles.strip() else []
        history = fee_history.get_fee_history(RpcClient(args.network), args.count, args.block, percentiles)
        result = dict(asdict(history), next_base_fee=history.next_base_fee, suggested=history.suggest_fees())
    else:
        raise ValueError(f"unknown command {command}")

    print(json.dumps(result, indent=2, default=_json_default))
    return 0
