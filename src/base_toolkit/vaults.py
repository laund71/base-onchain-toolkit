"""Read-only ERC-4626 tokenized vault readers and offline share math."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Sequence

from base_toolkit.blocks import normalize_block_tag
from base_toolkit.checksum import to_checksum_address
from base_toolkit.codec import decode, encode, encode_call, hex_to_bytes
from base_toolkit.rpc import RpcClient, RpcError


def _address(value: str) -> str:
    encode(["address"], [value])
    return to_checksum_address(value)


def _uint(value: int, label: str) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or not 0 <= value < 2**256:
        raise ValueError(f"{label} must be an integer between 0 and 2**256 - 1")
    return value


def _read(
    client: RpcClient,
    target: str,
    signature: str,
    outputs: Sequence[str],
    block: str,
    values: Sequence[Any] = (),
) -> tuple[Any, ...]:
    try:
        raw = client.eth_call(target, encode_call(signature, values), block)
    except RpcError as exc:
        raise RpcError(f"{signature} read failed for {target}: {exc}") from exc
    try:
        payload = hex_to_bytes(raw)
        if not payload:
            raise ValueError("empty response")
        return decode(outputs, payload)
    except ValueError as exc:
        raise RpcError(f"invalid {signature} response from {target}: {exc}") from exc


@dataclass(frozen=True)
class VaultState:
    """Snapshot of an ERC-4626 vault. Amounts are integer base units."""

    address: str
    asset: str
    total_assets: int
    total_supply: int
    decimals: int

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def get_vault_state(client: RpcClient, vault: str, block: str | int = "latest") -> VaultState:
    """Read the underlying asset, total assets, share supply, and share decimals."""
    target = _address(vault)
    tag = normalize_block_tag(block)
    (asset,) = _read(client, target, "asset()", ["address"], tag)
    (total_assets,) = _read(client, target, "totalAssets()", ["uint256"], tag)
    (total_supply,) = _read(client, target, "totalSupply()", ["uint256"], tag)
    (decimals,) = _read(client, target, "decimals()", ["uint8"], tag)
    return VaultState(target, to_checksum_address(asset), total_assets, total_supply, decimals)


def convert_to_shares(client: RpcClient, vault: str, assets: int, block: str | int = "latest") -> int:
    """Ask the vault how many shares a deposit of assets would mint, ignoring fees."""
    target = _address(vault)
    amount = _uint(assets, "assets")
    (shares,) = _read(
        client, target, "convertToShares(uint256)", ["uint256"], normalize_block_tag(block), [amount]
    )
    return shares


def convert_to_assets(client: RpcClient, vault: str, shares: int, block: str | int = "latest") -> int:
    """Ask the vault how many assets a share amount would redeem, ignoring fees."""
    target = _address(vault)
    amount = _uint(shares, "shares")
    (assets,) = _read(
        client, target, "convertToAssets(uint256)", ["uint256"], normalize_block_tag(block), [amount]
    )
    return assets


def preview_deposit(client: RpcClient, vault: str, assets: int, block: str | int = "latest") -> int:
    """Preview shares minted by depositing assets, including vault fees."""
    target = _address(vault)
    amount = _uint(assets, "assets")
    (shares,) = _read(
        client, target, "previewDeposit(uint256)", ["uint256"], normalize_block_tag(block), [amount]
    )
    return shares


def preview_redeem(client: RpcClient, vault: str, shares: int, block: str | int = "latest") -> int:
    """Preview assets returned by redeeming shares, including vault fees."""
    target = _address(vault)
    amount = _uint(shares, "shares")
    (assets,) = _read(
        client, target, "previewRedeem(uint256)", ["uint256"], normalize_block_tag(block), [amount]
    )
    return assets


def max_deposit(client: RpcClient, vault: str, receiver: str, block: str | int = "latest") -> int:
    """Read the maximum assets that can be deposited for a receiver."""
    target = _address(vault)
    owner = _address(receiver)
    (assets,) = _read(
        client, target, "maxDeposit(address)", ["uint256"], normalize_block_tag(block), [owner]
    )
    return assets


def preview_shares_offline(assets: int, total_assets: int, total_supply: int, decimals_offset: int = 0) -> int:
    """Estimate shares for assets with the ERC-4626 virtual offset, rounding down.

    shares = assets * (totalSupply + 10**decimals_offset) / (totalAssets + 1)
    This matches OpenZeppelin's default conversion when no fees apply. It does
    not call the chain and does not account for vault-specific rounding.
    """
    assets = _uint(assets, "assets")
    total_assets = _uint(total_assets, "total assets")
    total_supply = _uint(total_supply, "total supply")
    if not isinstance(decimals_offset, int) or isinstance(decimals_offset, bool) or not 0 <= decimals_offset <= 18:
        raise ValueError("decimals offset must be an integer between 0 and 18")
    return assets * (total_supply + 10**decimals_offset) // (total_assets + 1)


def preview_assets_offline(shares: int, total_assets: int, total_supply: int, decimals_offset: int = 0) -> int:
    """Estimate assets for shares with the ERC-4626 virtual offset, rounding down.

    assets = shares * (totalAssets + 1) / (totalSupply + 10**decimals_offset)
    """
    shares = _uint(shares, "shares")
    total_assets = _uint(total_assets, "total assets")
    total_supply = _uint(total_supply, "total supply")
    if not isinstance(decimals_offset, int) or isinstance(decimals_offset, bool) or not 0 <= decimals_offset <= 18:
        raise ValueError("decimals offset must be an integer between 0 and 18")
    return shares * (total_assets + 1) // (total_supply + 10**decimals_offset)
