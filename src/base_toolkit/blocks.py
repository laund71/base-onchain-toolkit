"""Read-only block, transaction, and receipt lookups on Base."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from base_toolkit.abi import normalize_address
from base_toolkit.rpc import RpcClient, RpcError, from_hex, to_hex


def _require_object(value: Any, label: str) -> dict[str, Any]:
    if value is None:
        raise RpcError(f"{label} was not found")
    if not isinstance(value, dict):
        raise RpcError(f"{label} response was not an object")
    return value


def _optional_hex(value: Any) -> int | None:
    if value is None:
        return None
    return from_hex(value)


def _optional_address(value: Any) -> str | None:
    if value is None:
        return None
    return normalize_address(value)


def normalize_block_tag(block: str | int) -> str:
    """Return a JSON-RPC block tag such as latest, or a hex block number."""
    if isinstance(block, bool):
        raise ValueError("block tag must be a block number or tag")
    if isinstance(block, int):
        return to_hex(block)
    if not isinstance(block, str):
        raise ValueError("block tag must be a block number or tag")
    tag = block.strip().lower()
    if tag in {"latest", "earliest", "pending", "safe", "finalized"}:
        return tag
    if tag.startswith("0x"):
        return to_hex(from_hex(tag))
    if tag.isdigit():
        return to_hex(int(tag))
    raise ValueError(f"unsupported block tag {block!r}")


def normalize_tx_hash(tx_hash: str) -> str:
    if not isinstance(tx_hash, str):
        raise ValueError("transaction hash must be a string")
    value = tx_hash.strip()
    if not value.startswith(("0x", "0X")):
        raise ValueError(f"transaction hash must start with 0x: {tx_hash!r}")
    body = value[2:]
    if len(body) != 64:
        raise ValueError(f"transaction hash must be 32 bytes: {tx_hash!r}")
    try:
        int(body, 16)
    except ValueError as exc:
        raise ValueError(f"transaction hash is not hex: {tx_hash!r}") from exc
    return "0x" + body.lower()


@dataclass(frozen=True)
class BlockSummary:
    number: int
    hash: str
    timestamp: int
    gas_used: int
    gas_limit: int
    base_fee_per_gas: int | None
    transaction_count: int


@dataclass(frozen=True)
class TransactionSummary:
    hash: str
    block_number: int | None
    from_address: str
    to_address: str | None
    value_wei: int
    nonce: int
    gas: int
    input_size: int


@dataclass(frozen=True)
class ReceiptSummary:
    transaction_hash: str
    block_number: int
    status: int | None
    gas_used: int
    effective_gas_price: int | None
    l1_fee: int | None
    contract_address: str | None
    log_count: int

    @property
    def succeeded(self) -> bool | None:
        if self.status is None:
            return None
        return self.status == 1


def get_block(client: RpcClient, block: str | int = "latest", full_transactions: bool = False) -> BlockSummary:
    """Fetch a block header summary. Transaction bodies are counted, not returned."""
    tag = normalize_block_tag(block)
    raw = _require_object(client.call("eth_getBlockByNumber", [tag, bool(full_transactions)]), f"block {tag}")
    transactions = raw.get("transactions") or []
    if not isinstance(transactions, list):
        raise RpcError("block transactions field was not a list")
    return BlockSummary(
        number=from_hex(raw["number"]),
        hash=str(raw["hash"]).lower(),
        timestamp=from_hex(raw["timestamp"]),
        gas_used=from_hex(raw["gasUsed"]),
        gas_limit=from_hex(raw["gasLimit"]),
        base_fee_per_gas=_optional_hex(raw.get("baseFeePerGas")),
        transaction_count=len(transactions),
    )


def get_transaction(client: RpcClient, tx_hash: str) -> TransactionSummary:
    """Fetch one transaction by hash."""
    normalized = normalize_tx_hash(tx_hash)
    raw = _require_object(client.call("eth_getTransactionByHash", [normalized]), f"transaction {normalized}")
    data = raw.get("input") or "0x"
    if not isinstance(data, str) or not data.startswith(("0x", "0X")):
        raise RpcError("transaction input was not hex")
    body = data[2:]
    if len(body) % 2:
        raise RpcError("transaction input has an odd number of hex digits")
    return TransactionSummary(
        hash=str(raw.get("hash") or normalized).lower(),
        block_number=_optional_hex(raw.get("blockNumber")),
        from_address=normalize_address(raw["from"]),
        to_address=_optional_address(raw.get("to")),
        value_wei=from_hex(raw.get("value") or "0x0"),
        nonce=from_hex(raw["nonce"]),
        gas=from_hex(raw["gas"]),
        input_size=len(body) // 2,
    )


def get_receipt(client: RpcClient, tx_hash: str) -> ReceiptSummary:
    """Fetch a transaction receipt, including the Base L1 fee when present."""
    normalized = normalize_tx_hash(tx_hash)
    raw = _require_object(client.call("eth_getTransactionReceipt", [normalized]), f"receipt {normalized}")
    logs = raw.get("logs") or []
    if not isinstance(logs, list):
        raise RpcError("receipt logs field was not a list")
    return ReceiptSummary(
        transaction_hash=str(raw.get("transactionHash") or normalized).lower(),
        block_number=from_hex(raw["blockNumber"]),
        status=_optional_hex(raw.get("status")),
        gas_used=from_hex(raw["gasUsed"]),
        effective_gas_price=_optional_hex(raw.get("effectiveGasPrice")),
        l1_fee=_optional_hex(raw.get("l1Fee")),
        contract_address=_optional_address(raw.get("contractAddress")),
        log_count=len(logs),
    )
