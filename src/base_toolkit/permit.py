"""Offline ERC-2612 permit typed data and read-only nonce lookups."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from base_toolkit.blocks import normalize_block_tag
from base_toolkit.checksum import to_checksum_address
from base_toolkit.codec import decode, encode, encode_call, hex_to_bytes
from base_toolkit.eip712 import hash_typed_data
from base_toolkit.rpc import RpcClient, RpcError

PERMIT_TYPES = {
    "Permit": [
        {"name": "owner", "type": "address"},
        {"name": "spender", "type": "address"},
        {"name": "value", "type": "uint256"},
        {"name": "nonce", "type": "uint256"},
        {"name": "deadline", "type": "uint256"},
    ]
}


def _address(value: str) -> str:
    encode(["address"], [value])
    return to_checksum_address(value)


def _uint(value: int, label: str) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or not 0 <= value < 2**256:
        raise ValueError(f"{label} must be an integer between 0 and 2**256 - 1")
    return value


def build_permit_typed_data(
    *,
    token_name: str,
    version: str,
    chain_id: int,
    verifying_contract: str,
    owner: str,
    spender: str,
    value: int,
    nonce: int,
    deadline: int,
) -> dict[str, Any]:
    """Build ERC-2612 Permit typed data. This does not sign or submit anything."""
    if not isinstance(token_name, str) or not token_name:
        raise ValueError("token name must be a non-empty string")
    if not isinstance(version, str) or not version:
        raise ValueError("version must be a non-empty string")
    chain = _uint(chain_id, "chain id")
    if chain == 0:
        raise ValueError("chain id must be positive")
    return {
        "types": {
            "EIP712Domain": [
                {"name": "name", "type": "string"},
                {"name": "version", "type": "string"},
                {"name": "chainId", "type": "uint256"},
                {"name": "verifyingContract", "type": "address"},
            ],
            "Permit": [dict(field) for field in PERMIT_TYPES["Permit"]],
        },
        "primaryType": "Permit",
        "domain": {
            "name": token_name,
            "version": version,
            "chainId": chain,
            "verifyingContract": _address(verifying_contract),
        },
        "message": {
            "owner": _address(owner),
            "spender": _address(spender),
            "value": _uint(value, "value"),
            "nonce": _uint(nonce, "nonce"),
            "deadline": _uint(deadline, "deadline"),
        },
    }


def hash_permit(**kwargs: Any) -> bytes:
    """Return the EIP-712 digest for an ERC-2612 permit."""
    return hash_typed_data(build_permit_typed_data(**kwargs))


@dataclass(frozen=True)
class PermitNonce:
    token: str
    owner: str
    nonce: int
    domain_separator: str | None


def _call(client: RpcClient, token: str, data: str, block: str) -> bytes:
    try:
        raw = client.eth_call(token, data, block)
    except RpcError as exc:
        raise RpcError(f"permit read failed for {token}: {exc}") from exc
    try:
        payload = hex_to_bytes(raw)
    except ValueError as exc:
        raise RpcError(f"invalid permit response from {token}") from exc
    return payload


def get_permit_nonce(
    client: RpcClient,
    token: str,
    owner: str,
    block: str | int = "latest",
    include_domain: bool = True,
) -> PermitNonce:
    """Read nonces(owner) and, when available, DOMAIN_SEPARATOR()."""
    target = _address(token)
    holder = _address(owner)
    tag = normalize_block_tag(block)
    payload = _call(client, target, encode_call("nonces(address)", [holder]), tag)
    try:
        (nonce,) = decode(["uint256"], payload)
    except ValueError as exc:
        raise RpcError(f"invalid nonces(address) response from {target}") from exc
    separator = None
    if include_domain:
        try:
            domain = _call(client, target, encode_call("DOMAIN_SEPARATOR()"), tag)
            (word,) = decode(["bytes32"], domain)
            separator = "0x" + word.hex()
        except RpcError:
            separator = None
    return PermitNonce(target, holder, nonce, separator)
