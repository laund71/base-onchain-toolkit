"""Read-only Ownable and AccessControl role checks."""

from __future__ import annotations

from base_toolkit.blocks import normalize_block_tag
from base_toolkit.checksum import to_checksum_address
from base_toolkit.codec import decode, encode, encode_call, hex_to_bytes
from base_toolkit.keccak import keccak256
from base_toolkit.rpc import RpcClient, RpcError

DEFAULT_ADMIN_ROLE = "0x" + "00" * 32


def _address(value: str) -> str:
    encode(["address"], [value])
    return to_checksum_address(value)


def role_id(name: str) -> str:
    """Return the bytes32 role id for a role name, or normalize an existing id.

    OpenZeppelin role ids are keccak256(name). DEFAULT_ADMIN_ROLE is bytes32(0).
    A 32-byte hex value is returned unchanged, lowercased.
    """
    if not isinstance(name, str) or not name:
        raise ValueError("role must be a non-empty name or 32-byte hex id")
    if name.startswith("0x") or name.startswith("0X"):
        raw = hex_to_bytes(name)
        if len(raw) != 32:
            raise ValueError("role id must be 32 bytes")
        return "0x" + raw.hex()
    return "0x" + keccak256(name.encode("utf-8")).hex()


def _read(client: RpcClient, target: str, data: str, outputs: list[str], block: str, label: str):
    try:
        raw = client.eth_call(target, data, block)
    except RpcError as exc:
        raise RpcError(f"{label} read failed for {target}: {exc}") from exc
    try:
        payload = hex_to_bytes(raw)
        if not payload:
            raise ValueError("empty response")
        return decode(outputs, payload)
    except ValueError as exc:
        raise RpcError(f"invalid {label} response from {target}: {exc}") from exc


def get_owner(client: RpcClient, contract: str, block: str | int = "latest") -> str:
    """Read Ownable.owner()."""
    target = _address(contract)
    (owner,) = _read(client, target, encode_call("owner()"), ["address"], normalize_block_tag(block), "owner()")
    return to_checksum_address(owner)


def has_role(client: RpcClient, contract: str, role: str, account: str, block: str | int = "latest") -> bool:
    """Read AccessControl.hasRole(role, account)."""
    target = _address(contract)
    holder = _address(account)
    role_bytes = bytes.fromhex(role_id(role)[2:])
    (allowed,) = _read(
        client,
        target,
        encode_call("hasRole(bytes32,address)", [role_bytes, holder]),
        ["bool"],
        normalize_block_tag(block),
        "hasRole(bytes32,address)",
    )
    return allowed


def get_role_admin(client: RpcClient, contract: str, role: str, block: str | int = "latest") -> str:
    """Read AccessControl.getRoleAdmin(role) as a bytes32 hex id."""
    target = _address(contract)
    role_bytes = bytes.fromhex(role_id(role)[2:])
    (admin,) = _read(
        client,
        target,
        encode_call("getRoleAdmin(bytes32)", [role_bytes]),
        ["bytes32"],
        normalize_block_tag(block),
        "getRoleAdmin(bytes32)",
    )
    return "0x" + admin.hex()
