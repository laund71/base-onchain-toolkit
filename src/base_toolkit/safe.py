"""Read-only Safe multisig configuration and enabled module lookups.

All reads in a snapshot use the same block. This module never signs or sends
transactions.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Sequence

from base_toolkit.blocks import normalize_block_tag
from base_toolkit.checksum import to_checksum_address
from base_toolkit.codec import decode, encode, encode_call, hex_to_bytes
from base_toolkit.rpc import RpcClient, RpcError

SENTINEL_MODULES = "0x0000000000000000000000000000000000000001"
ZERO_ADDRESS = "0x" + "00" * 20
MAX_MODULE_PAGES = 20


def _address(value: str) -> str:
    encode(["address"], [value])
    return to_checksum_address(value)


def _read(client: RpcClient, target: str, signature: str, values: Sequence[Any], outputs: list[str], block: str):
    try:
        raw = client.eth_call(target, encode_call(signature, values), block)
    except RpcError as exc:
        raise RpcError(f"{signature} read failed for {target}: {exc}") from exc
    try:
        return decode(outputs, hex_to_bytes(raw))
    except ValueError as exc:
        raise RpcError(f"invalid {signature} response from {target}: {exc}") from exc


def _pin(client: RpcClient, block: str | int) -> str:
    tag = normalize_block_tag(block)
    if tag.startswith("0x"):
        return tag
    if tag == "latest":
        return normalize_block_tag(client.block_number())
    raw = client.call("eth_getBlockByNumber", [tag, False])
    if not isinstance(raw, dict) or not isinstance(raw.get("number"), str):
        raise RpcError(f"block {tag} was not found")
    return normalize_block_tag(raw["number"])


@dataclass(frozen=True)
class SafeSnapshot:
    safe: str
    version: str
    owners: tuple[str, ...]
    threshold: int
    nonce: int
    balance_wei: int
    modules: tuple[str, ...]
    initialized: bool
    block: str

    def to_dict(self) -> dict[str, Any]:
        result = asdict(self)
        result["owners"] = list(self.owners)
        result["modules"] = list(self.modules)
        return result


def _modules(client: RpcClient, target: str, tag: str, page_size: int) -> tuple[str, ...]:
    sentinel = to_checksum_address(SENTINEL_MODULES)
    start = sentinel
    seen_cursors: set[str] = set()
    modules: list[str] = []
    seen_modules: set[str] = set()
    for _ in range(MAX_MODULE_PAGES):
        if start in seen_cursors:
            raise RpcError(f"Safe module pagination cycle for {target}")
        seen_cursors.add(start)
        page, next_cursor = _read(
            client,
            target,
            "getModulesPaginated(address,uint256)",
            [start, page_size],
            ["address[]", "address"],
            tag,
        )
        if len(page) > page_size:
            raise RpcError(f"Safe returned too many modules for {target}")
        for module in page:
            module = to_checksum_address(module)
            if module in {ZERO_ADDRESS, sentinel} or module in seen_modules:
                raise RpcError(f"Safe returned an invalid or duplicate module for {target}")
            seen_modules.add(module)
            modules.append(module)
        next_cursor = to_checksum_address(next_cursor)
        if next_cursor == sentinel:
            return tuple(modules)
        if next_cursor == ZERO_ADDRESS:
            raise RpcError(f"Safe returned a zero module pagination cursor for {target}")
        start = next_cursor
    raise RpcError(f"Safe module pagination exceeded {MAX_MODULE_PAGES} pages for {target}")


def get_safe(
    client: RpcClient,
    safe: str,
    block: str | int = "latest",
    owner: str | None = None,
    page_size: int = 50,
) -> dict[str, Any]:
    """Read Safe owners, threshold, nonce, native balance, and enabled modules.

    If owner is supplied, the result also reports whether that address is an owner.
    """
    target = _address(safe)
    checked_owner = _address(owner) if owner is not None else None
    if not isinstance(page_size, int) or isinstance(page_size, bool) or not 1 <= page_size <= 100:
        raise ValueError("page_size must be an integer between 1 and 100")
    tag = _pin(client, block)

    (owners_raw,) = _read(client, target, "getOwners()", [], ["address[]"], tag)
    (threshold,) = _read(client, target, "getThreshold()", [], ["uint256"], tag)
    (nonce,) = _read(client, target, "nonce()", [], ["uint256"], tag)
    (version,) = _read(client, target, "VERSION()", [], ["string"], tag)
    owners = tuple(to_checksum_address(item) for item in owners_raw)
    if len(set(owners)) != len(owners) or any(item in {ZERO_ADDRESS, SENTINEL_MODULES} for item in owners):
        raise RpcError(f"invalid Safe owner list for {target}")
    initialized = bool(owners)
    if (initialized and not 1 <= threshold <= len(owners)) or (not initialized and threshold != 0):
        raise RpcError(f"invalid Safe threshold for {target}")

    balance = client.call("eth_getBalance", [target, tag])
    try:
        if not isinstance(balance, str) or not balance.startswith("0x") or len(balance) <= 2:
            raise ValueError("invalid balance")
        digits = balance[2:]
        if any(char not in "0123456789abcdefABCDEF" for char in digits):
            raise ValueError("invalid balance")
        balance_wei = int(digits, 16)
    except ValueError as exc:
        raise RpcError(f"invalid eth_getBalance response for {target}") from exc

    modules = _modules(client, target, tag, page_size)
    result = SafeSnapshot(
        safe=target,
        version=version,
        owners=owners,
        threshold=threshold,
        nonce=nonce,
        balance_wei=balance_wei,
        modules=modules,
        initialized=initialized,
        block=tag,
    ).to_dict()
    if checked_owner is not None:
        result["checked_owner"] = checked_owner
        result["is_owner"] = checked_owner in owners
    return result
