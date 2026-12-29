"""Read-only event log queries and decoding for Solidity events."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from base_toolkit.blocks import normalize_block_tag, normalize_tx_hash
from base_toolkit.codec import (
    _parameter_type,
    _split_params,
    _type,
    decode,
    encode,
    hex_to_bytes,
)
from base_toolkit.keccak import keccak256_hex
from base_toolkit.rpc import RpcClient, RpcError


def _bytes32(value: str) -> str:
    raw = hex_to_bytes(value)
    if len(raw) != 32:
        raise ValueError("topic must be 32 bytes")
    return "0x" + raw.hex()


def _address(value: str) -> str:
    encode(["address"], [value])
    return "0x" + value[2:].lower()


def _is_reference(kind: Any) -> bool:
    return kind.kind in {"bytes", "string", "array", "fixed", "tuple"}


def _indexed_encoding(kind: Any, value: Any) -> bytes:
    if not _is_reference(kind):
        return encode([kind.canonical], [value])
    if kind.kind in {"string", "bytes"}:
        return value.encode("utf-8") if kind.kind == "string" else bytes(value)
    parts = []
    for index, item in enumerate(value):
        child = kind.elements[index] if kind.kind == "tuple" else kind.elements[0]
        encoded = _indexed_encoding(child, item)
        parts.append(encoded + b"\x00" * ((-len(encoded)) % 32))
    return b"".join(parts)


@dataclass(frozen=True)
class EventField:
    name: str
    type: str
    indexed: bool = False


@dataclass(frozen=True, init=False)
class EventDefinition:
    name: str
    fields: tuple[EventField, ...]
    anonymous: bool

    def __init__(self, signature: str, anonymous: bool = False) -> None:
        if not isinstance(signature, str):
            raise ValueError("event signature must be a string")
        text = signature.strip()
        if text.startswith("event "):
            text = text[6:].strip()
        if text.endswith(" anonymous"):
            anonymous = True
            text = text[: -len(" anonymous")].strip()
        match = re.fullmatch(r"([A-Za-z_$][A-Za-z0-9_$]*)\s*\((.*)\)", text, re.S)
        if match is None:
            raise ValueError(f"invalid event signature {signature!r}")
        fields = []
        for index, param in enumerate(_split_params(match.group(2))):
            kind = _parameter_type(param)
            # Find modifiers outside nested tuple definitions.
            depth = 0
            outer = []
            for char in param:
                if char == "(":
                    depth += 1
                    outer.append("(" if depth == 1 else "")
                elif char == ")":
                    depth -= 1
                    outer.append(")" if depth == 0 else "")
                elif depth == 0:
                    outer.append(char)
            outer_text = "".join(outer)
            tokens = outer_text.split()
            modifiers = tokens[1:]
            indexed_count = modifiers.count("indexed")
            if indexed_count > 1:
                raise ValueError("duplicate indexed modifier")
            names = [token for token in modifiers if token != "indexed"]
            data_locations = {"memory", "calldata", "storage"}
            names = [token for token in names if token not in data_locations]
            if len(names) > 1:
                raise ValueError(f"invalid event parameter {param!r}")
            fields.append(EventField(names[0] if names else f"arg{index}", kind, bool(indexed_count)))
        max_topics = 4 if anonymous else 3
        if sum(item.indexed for item in fields) > max_topics:
            raise ValueError("event has too many indexed parameters")
        if len({item.name for item in fields}) != len(fields):
            raise ValueError("event parameter names must be unique")
        object.__setattr__(self, "name", match.group(1))
        object.__setattr__(self, "fields", tuple(fields))
        object.__setattr__(self, "anonymous", bool(anonymous))

    @property
    def signature(self) -> str:
        return f"{self.name}({','.join(item.type for item in self.fields)})"

    @property
    def topic(self) -> str:
        return keccak256_hex(self.signature.encode("utf-8"))

    def topic_for(self, name: str, value: Any) -> str:
        """Encode one indexed argument for use as a log filter."""
        for item in self.fields:
            if item.name == name:
                if not item.indexed:
                    raise ValueError(f"{name} is not an indexed event parameter")
                encoded = encode([item.type], [value])
                kind = _type(item.type)
                if _is_reference(kind):
                    return keccak256_hex(_indexed_encoding(kind, value))
                return "0x" + encoded.hex()
        raise ValueError(f"unknown event parameter {name!r}")

    def decode(self, topics: Sequence[str], data: str) -> dict[str, Any]:
        if not isinstance(topics, (list, tuple)):
            raise ValueError("log topics must be a list")
        normalized = [_bytes32(topic) for topic in topics]
        if not self.anonymous:
            if not normalized or normalized[0] != self.topic:
                raise ValueError("log does not match the event signature")
            normalized = normalized[1:]
        indexed = [item for item in self.fields if item.indexed]
        plain = [item for item in self.fields if not item.indexed]
        if len(normalized) != len(indexed):
            raise ValueError("log topic count does not match the event")
        values: dict[str, Any] = {}
        remaining_topics = iter(normalized)
        remaining_data = iter(decode([item.type for item in plain], hex_to_bytes(data)))
        for item in self.fields:
            if item.indexed:
                topic = next(remaining_topics)
                if _is_reference(_type(item.type)):
                    # Indexed arrays, strings, bytes, and structs are stored as Keccak hashes.
                    values[item.name] = topic
                else:
                    values[item.name] = decode([item.type], topic)[0]
            else:
                values[item.name] = next(remaining_data)
        return values


ERC20_TRANSFER = EventDefinition("Transfer(address indexed from, address indexed to, uint256 value)")
ERC20_APPROVAL = EventDefinition("Approval(address indexed owner, address indexed spender, uint256 value)")
ERC721_TRANSFER = EventDefinition("Transfer(address indexed from, address indexed to, uint256 indexed tokenId)")
ERC721_APPROVAL = EventDefinition("Approval(address indexed owner, address indexed approved, uint256 indexed tokenId)")
APPROVAL_FOR_ALL = EventDefinition("ApprovalForAll(address indexed owner, address indexed operator, bool approved)")
ERC1155_TRANSFER_SINGLE = EventDefinition(
    "TransferSingle(address indexed operator, address indexed from, address indexed to, uint256 id, uint256 value)"
)
ERC1155_TRANSFER_BATCH = EventDefinition(
    "TransferBatch(address indexed operator, address indexed from, address indexed to, uint256[] ids, uint256[] values)"
)

STANDARD_EVENTS = (
    ERC20_TRANSFER,
    ERC721_TRANSFER,
    ERC20_APPROVAL,
    ERC721_APPROVAL,
    APPROVAL_FOR_ALL,
    ERC1155_TRANSFER_SINGLE,
    ERC1155_TRANSFER_BATCH,
)


@dataclass(frozen=True)
class EventLog:
    address: str
    topics: tuple[str, ...]
    data: str
    block_number: int | None = None
    transaction_hash: str | None = None
    log_index: int | None = None
    removed: bool = False
    event: str | None = None
    args: Mapping[str, Any] | None = None


def _quantity(value: Any, label: str) -> int | None:
    if value is None:
        return None
    if not isinstance(value, str) or not re.fullmatch(r"0[xX][0-9a-fA-F]+", value):
        raise RpcError(f"invalid {label} in event log")
    return int(value, 16)


def parse_log(raw: Any, definitions: Sequence[EventDefinition] = STANDARD_EVENTS) -> EventLog:
    """Parse a log and decode it when exactly one event definition matches.

    Unrecognized logs are returned with event and args set to None.
    """
    if not isinstance(raw, dict):
        raise RpcError("event log was not an object")
    try:
        address = _address(raw["address"])
        topics_raw = raw.get("topics", [])
        if not isinstance(topics_raw, list) or len(topics_raw) > 4:
            raise ValueError("invalid log topics")
        topics = tuple(_bytes32(topic) for topic in topics_raw)
        data = "0x" + hex_to_bytes(raw.get("data", "0x")).hex()
        tx = raw.get("transactionHash")
        if tx is not None:
            tx = _bytes32(tx)
        removed = raw.get("removed", False)
        if not isinstance(removed, bool):
            raise ValueError("removed flag must be boolean")
    except (KeyError, ValueError, TypeError) as exc:
        raise RpcError(f"invalid event log: {exc}") from exc

    matches: list[tuple[str, dict[str, Any]]] = []
    for definition in definitions:
        try:
            args = definition.decode(topics, data)
        except ValueError:
            continue
        matches.append((definition.name, args))
    event, args_out = matches[0] if len(matches) == 1 else (None, None)
    return EventLog(
        address=address,
        topics=topics,
        data=data,
        block_number=_quantity(raw.get("blockNumber"), "blockNumber"),
        transaction_hash=tx,
        log_index=_quantity(raw.get("logIndex"), "logIndex"),
        removed=removed,
        event=event,
        args=args_out,
    )


def _block_number(client: RpcClient, block: str | int) -> int:
    tag = normalize_block_tag(block)
    if tag.startswith("0x"):
        return int(tag, 16)
    if tag == "earliest":
        return 0
    if tag == "latest":
        return client.block_number()
    raw = client.call("eth_getBlockByNumber", [tag, False])
    if not isinstance(raw, dict) or raw.get("number") is None:
        raise RpcError(f"block {tag} was not found")
    number = _quantity(raw["number"], "blockNumber")
    assert number is not None
    return number


TopicFilter = str | Sequence[str] | None


def _topics(topics: Sequence[TopicFilter] | None) -> list[Any]:
    if topics is None:
        return []
    if isinstance(topics, (str, bytes)) or not isinstance(topics, Sequence):
        raise ValueError("topics must be a sequence")
    if len(topics) > 4:
        raise ValueError("at most four topic filters are allowed")
    result: list[Any] = []
    for topic in topics:
        if topic is None:
            result.append(None)
        elif isinstance(topic, str):
            result.append(_bytes32(topic))
        elif isinstance(topic, Sequence):
            if not topic:
                raise ValueError("topic alternatives cannot be empty")
            result.append([_bytes32(item) for item in topic])
        else:
            raise ValueError("invalid topic filter")
    return result


def get_logs(
    client: RpcClient,
    from_block: str | int,
    to_block: str | int = "latest",
    *,
    address: str | Sequence[str] | None = None,
    topics: Sequence[TopicFilter] | None = None,
    chunk_size: int = 2000,
    max_blocks: int = 100_000,
    definitions: Sequence[EventDefinition] = STANDARD_EVENTS,
) -> list[EventLog]:
    """Query an inclusive block range in bounded chunks, in ascending order.

    Both ends are resolved once so every chunk refers to a fixed range.
    """
    for label, value in (("chunk_size", chunk_size), ("max_blocks", max_blocks)):
        if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
            raise ValueError(f"{label} must be a positive integer")
    normalize_block_tag(from_block)
    normalize_block_tag(to_block)
    filters: dict[str, Any] = {"topics": _topics(topics)}
    if isinstance(address, str):
        filters["address"] = _address(address)
    elif address is not None:
        if isinstance(address, bytes) or not isinstance(address, Sequence) or not address:
            raise ValueError("address filter must be an address or a nonempty sequence")
        filters["address"] = [_address(item) for item in address]

    start = _block_number(client, from_block)
    end = _block_number(client, to_block)
    if start > end:
        raise ValueError("from_block must not be greater than to_block")
    if end - start + 1 > max_blocks:
        raise ValueError(f"requested range exceeds max_blocks ({max_blocks})")

    logs: list[EventLog] = []
    for chunk_start in range(start, end + 1, chunk_size):
        chunk_end = min(end, chunk_start + chunk_size - 1)
        query = dict(filters, fromBlock=hex(chunk_start), toBlock=hex(chunk_end))
        raw = client.call("eth_getLogs", [query])
        if not isinstance(raw, list):
            raise RpcError("eth_getLogs did not return a list")
        logs.extend(parse_log(item, definitions) for item in raw)
    return logs


def get_receipt_logs(
    client: RpcClient,
    tx_hash: str,
    definitions: Sequence[EventDefinition] = STANDARD_EVENTS,
) -> list[EventLog]:
    """Read and decode all event logs emitted by a transaction."""
    normalized = normalize_tx_hash(tx_hash)
    raw = client.call("eth_getTransactionReceipt", [normalized])
    if raw is None:
        raise RpcError(f"receipt {normalized} was not found")
    if not isinstance(raw, dict):
        raise RpcError("receipt response was not an object")
    logs = raw.get("logs")
    if not isinstance(logs, list):
        raise RpcError("receipt logs field was not a list")
    return [parse_log(item, definitions) for item in logs]
