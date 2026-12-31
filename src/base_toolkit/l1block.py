"""Read-only Base L1Block predeploy attributes."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from base_toolkit.blocks import normalize_block_tag
from base_toolkit.codec import decode, encode_call, hex_to_bytes
from base_toolkit.rpc import RpcClient, RpcError

# OP Stack L1Block predeploy. Same address on Base Mainnet and Base Sepolia.
L1_BLOCK = "0x4200000000000000000000000000000000000015"


def _read(client: RpcClient, signature: str, outputs: list[str], block: str) -> tuple[Any, ...]:
    try:
        raw = client.eth_call(L1_BLOCK, encode_call(signature), block)
    except RpcError as exc:
        raise RpcError(f"L1Block {signature} read failed: {exc}") from exc
    try:
        payload = hex_to_bytes(raw)
        if not payload:
            raise ValueError("empty response")
        return decode(outputs, payload)
    except ValueError as exc:
        raise RpcError(f"invalid L1Block {signature} response: {exc}") from exc


@dataclass(frozen=True)
class L1BlockAttributes:
    """Latest L1 origin data exposed by the Base L1Block predeploy."""

    number: int
    timestamp: int
    basefee: int
    block_hash: str
    sequence_number: int
    blob_basefee: int | None
    base_fee_scalar: int | None
    blob_base_fee_scalar: int | None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _optional(client: RpcClient, signature: str, kind: str, block: str) -> int | None:
    """Return None when an Ecotone-era getter is missing on an older deployment."""
    try:
        (value,) = _read(client, signature, [kind], block)
    except RpcError:
        return None
    return value


def get_l1_block_attributes(client: RpcClient, block: str | int = "latest") -> L1BlockAttributes:
    """Read L1 number, timestamp, base fee, hash, and sequence number.

    blobBaseFee, baseFeeScalar, and blobBaseFeeScalar are included when the
    predeploy exposes them. A missing optional getter is reported as None.
    """
    tag = normalize_block_tag(block)
    (number,) = _read(client, "number()", ["uint64"], tag)
    (timestamp,) = _read(client, "timestamp()", ["uint64"], tag)
    (basefee,) = _read(client, "basefee()", ["uint256"], tag)
    (block_hash,) = _read(client, "hash()", ["bytes32"], tag)
    (sequence_number,) = _read(client, "sequenceNumber()", ["uint64"], tag)
    blob_basefee = _optional(client, "blobBaseFee()", "uint256", tag)
    base_fee_scalar = _optional(client, "baseFeeScalar()", "uint32", tag)
    blob_base_fee_scalar = _optional(client, "blobBaseFeeScalar()", "uint32", tag)
    return L1BlockAttributes(
        number,
        timestamp,
        basefee,
        "0x" + block_hash.hex(),
        sequence_number,
        blob_basefee,
        base_fee_scalar,
        blob_base_fee_scalar,
    )
