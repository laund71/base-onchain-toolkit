"""CLI commands for Basename records, EAS data, storage, Safe, and Aerodrome."""

from __future__ import annotations

import argparse
import json
from typing import Any, Callable

from base_toolkit import aerodrome, basename_records, codec, contracts, eas_data, storage
from base_toolkit.rpc import RpcClient
from base_toolkit.safe import get_safe

COMMANDS = {
    "basename-records",
    "contenthash",
    "eas-encode",
    "eas-decode",
    "storage-slot",
    "storage-read",
    "safe",
    "aerodrome-find",
    "aerodrome-pool",
}


def _slot_arg(value: str) -> int | str:
    if value.isascii() and value.isdigit():
        return int(value)
    return value


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key {key!r}")
        result[key] = value
    return result


def _json(value: str, option: str) -> Any:
    try:
        return json.loads(value, object_pairs_hook=_unique_object)
    except json.JSONDecodeError as exc:
        raise ValueError(f"{option} must contain valid JSON") from exc


def register(add: Callable[..., argparse.ArgumentParser]) -> None:
    p = add("basename-records", "Read Basename text, contenthash, and multi-coin records", network=True)
    p.add_argument("--name", required=True)
    p.add_argument("--key", action="append", default=[], dest="keys", help="Case-sensitive text key; repeat for several")
    p.add_argument("--coin-type", type=int, action="append", default=[], dest="coin_types")
    p.add_argument("--evm-chain", type=int, action="append", default=[], help="Read the EVM address record for this chain id")
    p.add_argument("--content", action="store_true", help="Also read and decode contenthash")
    p.add_argument("--block", default="latest")

    p = add("contenthash", "Decode an ENSIP-7 content hash offline")
    p.add_argument("--data", required=True)

    p = add("eas-encode", "Encode named EAS attestation data offline")
    p.add_argument("--schema", required=True)
    p.add_argument("--values", default="{}", help="JSON object; bytes are 0x-prefixed hex strings")

    p = add("eas-decode", "Decode EAS attestation data offline or read it by uid", network=True)
    p.add_argument("--uid", help="Read an attestation and its schema from Base")
    p.add_argument("--schema", help="Schema for offline decoding")
    p.add_argument("--data", help="Offline attestation data as 0x hex")

    p = add("storage-slot", "Derive Solidity storage locations offline")
    p.add_argument("--slot", type=_slot_arg, default=0, help="Decimal slot number or 32-byte hex slot")
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--types", help="JSON array of consecutive field types")
    mode.add_argument("--key-type", help="Mapping key type; requires --key")
    mode.add_argument("--element-type", help="Array element type; requires --index")
    mode.add_argument("--namespace", help="ERC-7201 namespace")
    p.add_argument("--key", help="Mapping key encoded as JSON; bytes keys are JSON hex strings")
    p.add_argument("--index", type=int)
    p.add_argument("--fixed-size", type=int, help="Treat the array as fixed-size")

    p = add("storage-read", "Read and decode a contract storage value", network=True)
    p.add_argument("--contract", required=True)
    p.add_argument("--slot", type=_slot_arg, required=True, help="Decimal slot number or 32-byte hex slot")
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--type", help="Elementary value type")
    mode.add_argument("--array", help="Elementary type of a dynamic array")
    mode.add_argument("--bytes", action="store_true", help="Read dynamic bytes")
    mode.add_argument("--string", action="store_true", help="Read a UTF-8 string")
    p.add_argument("--offset", type=int, help="Byte offset for --type")
    p.add_argument("--start", type=int, help="First array index")
    p.add_argument("--limit", type=int, help="Maximum number of array elements")
    p.add_argument("--block", default="latest")

    p = add("safe", "Read Safe owners, threshold, balance, and enabled modules", network=True)
    p.add_argument("--safe", required=True)
    p.add_argument("--owner", help="Also check whether this address is an owner")
    p.add_argument("--page-size", type=int, default=50)
    p.add_argument("--block", default="latest")

    p = add("aerodrome-find", "Find an Aerodrome v2 pool through its factory", network=True)
    p.add_argument("--factory", required=True)
    p.add_argument("--token-a", required=True)
    p.add_argument("--token-b", required=True)
    p.add_argument("--stable", action="store_true")
    p.add_argument("--block", default="latest")

    p = add("aerodrome-pool", "Read an Aerodrome v2 pool and optionally quote a swap", network=True)
    p.add_argument("--pool", required=True)
    p.add_argument("--token-in")
    p.add_argument("--amount-in", type=int, help="Input amount in token base units")
    p.add_argument("--slippage-bps", type=int, default=50)
    p.add_argument("--block", default="latest")


def _storage_slot(args: argparse.Namespace) -> Any:
    if args.key_type is None and args.key is not None:
        raise ValueError("--key requires --key-type")
    if args.element_type is None and (args.index is not None or args.fixed_size is not None):
        raise ValueError("--index and --fixed-size require --element-type")
    if args.types is not None:
        types = _json(args.types, "--types")
        if not isinstance(types, list) or not all(isinstance(item, str) for item in types):
            raise ValueError("--types must be a JSON array of type strings")
        return {"locations": [location.to_dict() for location in storage.storage_layout(types, args.slot)]}
    if args.key_type is not None:
        if args.key is None:
            raise ValueError("--key-type requires --key")
        key = _json(args.key, "--key")
        if args.key_type == "bytes":
            key = codec.hex_to_bytes(key)
        return {"slot": storage.mapping_slot(args.slot, args.key_type, key), "offset": 0}
    if args.element_type is not None:
        if args.index is None:
            raise ValueError("--element-type requires --index")
        return storage.array_element_location(args.slot, args.element_type, args.index, args.fixed_size).to_dict()
    if args.slot != 0:
        raise ValueError("--namespace does not use --slot")
    return {"slot": storage.erc7201_slot(args.namespace), "offset": 0}


def _storage_read(args: argparse.Namespace, client_factory: Callable[..., RpcClient]) -> Any:
    if args.type is None and args.offset is not None:
        raise ValueError("--offset requires --type")
    if args.array is None and (args.start is not None or args.limit is not None):
        raise ValueError("--start and --limit require --array")
    client = client_factory(args.network)
    result: dict[str, Any] = {"network": client.network.name, "contract": args.contract, "slot": args.slot}
    if args.array is not None:
        result.update(storage.read_storage_array(
            client, args.contract, args.slot, args.array,
            start=0 if args.start is None else args.start,
            limit=32 if args.limit is None else args.limit,
            block=args.block,
        ))
    elif args.bytes or args.string:
        value = storage.read_storage_bytes(client, args.contract, args.slot, block=args.block)
        if args.string:
            try:
                result["value"] = value.decode("utf-8")
            except UnicodeDecodeError as exc:
                raise ValueError("stored string is not valid UTF-8") from exc
        else:
            result["value"] = "0x" + value.hex()
    else:
        # Validate the requested type and offset before making a network request.
        storage.decode_storage_value(bytes(32), args.type, 0 if args.offset is None else args.offset)
        word = contracts.get_storage(client, args.contract, args.slot, args.block)
        result["word"] = "0x" + word.hex()
        result["value"] = storage.decode_storage_value(word, args.type, 0 if args.offset is None else args.offset)
    return result


def run(args: argparse.Namespace, client_factory: Callable[..., RpcClient] = RpcClient) -> Any:
    command = args.command
    if command == "contenthash":
        return {"contenthash": basename_records.decode_contenthash(args.data)}
    if command == "eas-encode":
        values = _json(args.values, "--values")
        return {"data": eas_data.encode_attestation_data(args.schema, values)}
    if command == "storage-slot":
        return _storage_slot(args)
    if command == "storage-read":
        return _storage_read(args, client_factory)
    if command == "eas-decode":
        if args.uid is not None:
            if args.schema is not None or args.data is not None:
                raise ValueError("use either --uid or both --schema and --data")
            client = client_factory(args.network)
            return {"network": client.network.name, "result": eas_data.get_decoded_attestation(client, args.uid)}
        if args.schema is None or args.data is None:
            raise ValueError("use either --uid or both --schema and --data")
        return {"data": eas_data.decode_attestation_data(args.schema, args.data)}
    if command == "basename-records":
        coins = list(args.coin_types) + [basename_records.evm_coin_type(chain) for chain in args.evm_chain]
        client = client_factory(args.network)
        records = basename_records.get_basename_records(
            client, args.name, args.keys, coins, content=args.content, block=args.block
        )
        return dict(records.to_dict(), network=client.network.name)
    if command == "safe":
        client = client_factory(args.network)
        return dict(get_safe(client, args.safe, args.block, owner=args.owner, page_size=args.page_size),
                    network=client.network.name)
    if command == "aerodrome-find":
        client = client_factory(args.network)
        pool = aerodrome.find_aerodrome_pool(
            client, args.factory, args.token_a, args.token_b, stable=args.stable, block=args.block
        )
        return {"network": client.network.name, "factory": args.factory, "stable": args.stable, "pool": pool}
    if command == "aerodrome-pool":
        client = client_factory(args.network)
        return dict(aerodrome.get_aerodrome_pool(
            client, args.pool, args.block, token_in=args.token_in,
            amount_in=args.amount_in, slippage_bps=args.slippage_bps,
        ), network=client.network.name)
    raise ValueError(f"unknown command {command}")
