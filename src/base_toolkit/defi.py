"""Read-only ERC-20 metadata and Uniswap V2-style liquidity pair readers."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Sequence

from base_toolkit.blocks import normalize_block_tag
from base_toolkit.checksum import to_checksum_address
from base_toolkit.codec import decode, encode, encode_call, hex_to_bytes
from base_toolkit.rpc import RpcClient, RpcError
from base_toolkit.units import MAX_DECIMALS, format_units


def _address(value: str) -> str:
    encode(["address"], [value])
    return to_checksum_address(value)


@dataclass(frozen=True)
class TokenMetadata:
    """ERC-20 metadata. total_supply is expressed in integer base units."""

    address: str
    name: str
    symbol: str
    decimals: int
    total_supply: int

    @property
    def formatted_total_supply(self) -> str | None:
        """Human-readable supply, or None if decimals exceed the units module limit."""
        if self.decimals > MAX_DECIMALS:
            return None
        return format_units(self.total_supply, self.decimals, strip_zeros=True)

    def to_dict(self) -> dict[str, Any]:
        return dict(asdict(self), formatted_total_supply=self.formatted_total_supply)


@dataclass(frozen=True)
class PairReserves:
    """Uniswap V2-style pair tokens and current reserves."""

    address: str
    token0: str
    token1: str
    reserve0: int
    reserve1: int
    block_timestamp_last: int

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _read(client: RpcClient, target: str, signature: str, outputs: Sequence[str], block: str) -> tuple[Any, ...]:
    try:
        raw = client.eth_call(target, encode_call(signature), block)
    except RpcError as exc:
        raise RpcError(f"{signature} read failed for {target}: {exc}") from exc
    try:
        payload = hex_to_bytes(raw)
        if not payload:
            raise ValueError("empty response")
        return decode(outputs, payload)
    except ValueError as exc:
        raise RpcError(f"invalid {signature} response from {target}: {exc}") from exc


def _read_text(client: RpcClient, target: str, signature: str, block: str) -> str:
    try:
        raw = client.eth_call(target, encode_call(signature), block)
    except RpcError as exc:
        raise RpcError(f"{signature} read failed for {target}: {exc}") from exc
    try:
        payload = hex_to_bytes(raw)
        if len(payload) == 32:
            # Some older ERC-20 contracts return fixed bytes32 metadata.
            text, _, padding = payload.partition(bytes(1))
            if any(padding):
                raise ValueError("invalid bytes32 padding")
            return text.decode("utf-8")
        return decode(["string"], payload)[0]
    except ValueError as exc:
        raise RpcError(f"invalid {signature} response from {target}: {exc}") from exc


def get_token_metadata(client: RpcClient, token: str, block: str | int = "latest") -> TokenMetadata:
    """Read ERC-20 name, symbol, decimals, and total supply via eth_call.

    Legacy bytes32 name and symbol values are supported. Use an explicit block
    number to guarantee that all four reads observe the same chain state.
    """
    target = _address(token)
    tag = normalize_block_tag(block)
    name = _read_text(client, target, "name()", tag)
    symbol = _read_text(client, target, "symbol()", tag)
    (decimals,) = _read(client, target, "decimals()", ["uint8"], tag)
    (total_supply,) = _read(client, target, "totalSupply()", ["uint256"], tag)
    return TokenMetadata(target, name, symbol, decimals, total_supply)


def get_pair_reserves(client: RpcClient, pair: str, block: str | int = "latest") -> PairReserves:
    """Read token0, token1, and getReserves from a Uniswap V2-style pair."""
    target = _address(pair)
    tag = normalize_block_tag(block)
    (token0,) = _read(client, target, "token0()", ["address"], tag)
    (token1,) = _read(client, target, "token1()", ["address"], tag)
    reserve0, reserve1, timestamp = _read(
        client, target, "getReserves()", ["uint112", "uint112", "uint32"], tag
    )
    return PairReserves(
        address=target,
        token0=to_checksum_address(token0),
        token1=to_checksum_address(token1),
        reserve0=reserve0,
        reserve1=reserve1,
        block_timestamp_last=timestamp,
    )
