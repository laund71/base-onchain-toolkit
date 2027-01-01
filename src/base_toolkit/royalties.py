"""Read-only ERC-2981 NFT royalty lookups.

Reference: https://eips.ethereum.org/EIPS/eip-2981

royaltyInfo is a view call. These helpers never transfer tokens or pay royalties.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from base_toolkit.blocks import normalize_block_tag
from base_toolkit.checksum import to_checksum_address
from base_toolkit.codec import decode, encode, encode_call, hex_to_bytes
from base_toolkit.rpc import RpcClient, RpcError

ERC2981_INTERFACE_ID = "0x2a55205a"


def _address(value: str) -> str:
    encode(["address"], [value])
    return to_checksum_address(value)


def _uint256(value: int, label: str) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise ValueError(f"{label} must be a non-negative integer")
    if value >= 2**256:
        raise ValueError(f"{label} exceeds uint256")
    return value


def _read(
    client: RpcClient,
    target: str,
    data: str,
    outputs: list[str],
    block: str,
    label: str,
) -> tuple[Any, ...]:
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


@dataclass(frozen=True)
class RoyaltyInfo:
    """ERC-2981 royalty quote for one token id and sale price."""

    contract: str
    token_id: int
    sale_price: int
    receiver: str
    royalty_amount: int

    @property
    def royalty_bps(self) -> int | None:
        """Royalty as basis points of the sale price, rounded down.

        Returns None when the sale price is zero, because the ratio is undefined.
        """
        if self.sale_price == 0:
            return None
        return self.royalty_amount * 10_000 // self.sale_price

    def to_dict(self) -> dict[str, Any]:
        return {
            "contract": self.contract,
            "token_id": self.token_id,
            "sale_price": self.sale_price,
            "receiver": self.receiver,
            "royalty_amount": self.royalty_amount,
            "royalty_bps": self.royalty_bps,
        }


def get_royalty_info(
    client: RpcClient,
    contract: str,
    token_id: int,
    sale_price: int,
    block: str | int = "latest",
) -> RoyaltyInfo:
    """Read royaltyInfo(tokenId, salePrice)."""
    target = _address(contract)
    token_id = _uint256(token_id, "token id")
    sale_price = _uint256(sale_price, "sale price")
    receiver, amount = _read(
        client,
        target,
        encode_call("royaltyInfo(uint256,uint256)", [token_id, sale_price]),
        ["address", "uint256"],
        normalize_block_tag(block),
        "royaltyInfo(uint256,uint256)",
    )
    return RoyaltyInfo(
        contract=target,
        token_id=token_id,
        sale_price=sale_price,
        receiver=to_checksum_address(receiver),
        royalty_amount=amount,
    )


def supports_erc2981(
    client: RpcClient,
    contract: str,
    block: str | int = "latest",
) -> bool:
    """Return whether supportsInterface reports the ERC-2981 interface id."""
    target = _address(contract)
    interface_id = bytes.fromhex(ERC2981_INTERFACE_ID[2:])
    (supported,) = _read(
        client,
        target,
        encode_call("supportsInterface(bytes4)", [interface_id]),
        ["bool"],
        normalize_block_tag(block),
        "supportsInterface(bytes4)",
    )
    return supported
