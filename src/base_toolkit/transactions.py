"""Offline decoding of serialized EVM transactions.

This module never signs or broadcasts transactions and does not recover senders.
"""

from __future__ import annotations

from typing import Any

from base_toolkit.codec import hex_to_bytes
from base_toolkit.keccak import keccak256_hex
from base_toolkit.rlp import RLPItem, bytes_int, decode_rlp


def _raw(value: RLPItem, label: str) -> bytes:
    if not isinstance(value, bytes):
        raise ValueError(f"{label} must be a byte string")
    return value


def _list(value: RLPItem, label: str, length: int | None = None) -> list[RLPItem]:
    if not isinstance(value, list) or (length is not None and len(value) != length):
        raise ValueError(f"invalid {label}")
    return value


def _address(value: RLPItem, label: str) -> str:
    raw = _raw(value, label)
    if len(raw) != 20:
        raise ValueError(f"{label} must be a 20-byte address")
    return "0x" + raw.hex()


_FIELDS: dict[int, list[str]] = {
    1: ["chain_id", "nonce", "gas_price", "gas_limit", "to", "value", "data", "access_list"],
    2: ["chain_id", "nonce", "max_priority_fee_per_gas", "max_fee_per_gas", "gas_limit", "to", "value", "data", "access_list"],
    3: ["chain_id", "nonce", "max_priority_fee_per_gas", "max_fee_per_gas", "gas_limit", "to", "value", "data", "access_list", "max_fee_per_blob_gas", "blob_versioned_hashes"],
    4: ["chain_id", "nonce", "max_priority_fee_per_gas", "max_fee_per_gas", "gas_limit", "to", "value", "data", "access_list", "authorization_list"],
}
_NAMES = {0: "legacy", 1: "access-list", 2: "dynamic-fee", 3: "blob", 4: "set-code"}


def _field(name: str, value: RLPItem) -> Any:
    if name == "to":
        return None if value == b"" else _address(value, "to")
    if name == "data":
        return "0x" + _raw(value, "data").hex()
    if name == "access_list":
        result = []
        for entry in _list(value, "access list"):
            address, keys = _list(entry, "access list entry", 2)
            storage = []
            for key in _list(keys, "storage keys"):
                raw = _raw(key, "storage key")
                if len(raw) != 32:
                    raise ValueError("storage key must be 32 bytes")
                storage.append("0x" + raw.hex())
            result.append({"address": _address(address, "access list address"), "storage_keys": storage})
        return result
    if name == "blob_versioned_hashes":
        hashes = []
        for item in _list(value, "blob versioned hashes"):
            raw = _raw(item, "blob versioned hash")
            if len(raw) != 32:
                raise ValueError("blob versioned hash must be 32 bytes")
            hashes.append("0x" + raw.hex())
        if not hashes:
            raise ValueError("blob transaction must contain a blob versioned hash")
        return hashes
    if name == "authorization_list":
        authorizations = []
        for item in _list(value, "authorization list"):
            chain, address, nonce, parity, r, s = _list(item, "authorization", 6)
            parity_value = bytes_int(parity)
            if parity_value not in (0, 1):
                raise ValueError("invalid authorization parity")
            authorizations.append({
                "chain_id": bytes_int(chain),
                "address": _address(address, "authorization address"),
                "nonce": bytes_int(nonce),
                "y_parity": parity_value,
                "r": bytes_int(r),
                "s": bytes_int(s),
            })
        if not authorizations:
            raise ValueError("set-code transaction must contain an authorization")
        return authorizations
    return bytes_int(value)


def decode_raw_transaction(data: bytes | str) -> dict[str, Any]:
    """Decode legacy or typed transactions (types 0 through 4).

    Blob transactions use the execution-layer encoding, without network blobs.
    The returned hash identifies the supplied serialization. Signature validity
    is not checked.
    """
    raw = data if isinstance(data, bytes) else hex_to_bytes(data)
    if not raw:
        raise ValueError("transaction is empty")

    chain_id = None
    signature = None
    signed = False
    if raw[0] >= 0xC0:
        kind = 0
        items = _list(decode_rlp(raw), "legacy transaction")
        if len(items) not in (6, 9):
            raise ValueError("invalid legacy transaction field count")
        names = ["nonce", "gas_price", "gas_limit", "to", "value", "data"]
        if len(items) == 9:
            v, r, s = (bytes_int(item) for item in items[6:])
            if items[7] == b"" and items[8] == b"":
                chain_id = v
            else:
                signed = True
                signature = {"v": v, "r": r, "s": s}
                if v >= 35:
                    chain_id = (v - 35) // 2
                elif v not in (27, 28):
                    raise ValueError("invalid legacy signature v")
    else:
        kind = raw[0]
        if kind not in _FIELDS:
            raise ValueError(f"unsupported transaction type {kind}")
        if len(raw) == 1:
            raise ValueError("typed transaction payload is missing")
        items = _list(decode_rlp(raw[1:]), "typed transaction")
        names = _FIELDS[kind]
        if len(items) == len(names) + 3:
            signed = True
            parity, r, s = (bytes_int(item) for item in items[-3:])
            if parity not in (0, 1):
                raise ValueError("invalid signature parity")
            signature = {"y_parity": parity, "r": r, "s": s}
        elif len(items) != len(names):
            raise ValueError("invalid typed transaction field count")

    result: dict[str, Any] = {
        "type": kind,
        "type_name": _NAMES[kind],
        "signed": signed,
        "size": len(raw),
        "hash": keccak256_hex(raw),
        "chain_id": chain_id,
    }
    for name, value in zip(names, items):
        result[name] = _field(name, value)
    if kind in (3, 4) and result["to"] is None:
        raise ValueError("this transaction type does not support contract creation")
    result["selector"] = result["data"][:10] if result["to"] is not None and len(result["data"]) >= 10 else None
    result["signature"] = signature
    return result
