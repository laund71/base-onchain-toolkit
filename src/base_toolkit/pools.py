"""Read-only Uniswap V3 style pool state for Base.

slot0, liquidity, fee, tick spacing, and token addresses are view calls.
The quoted price is the raw token1/token0 ratio from sqrtPriceX96. It is not
adjusted for token decimals.
"""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from typing import Any

from base_toolkit.blocks import normalize_block_tag
from base_toolkit.checksum import to_checksum_address
from base_toolkit.codec import decode, encode, encode_call, hex_to_bytes
from base_toolkit.rpc import RpcClient, RpcError

Q96 = 1 << 96
SLOT0_TYPES = ["uint160", "int24", "uint16", "uint16", "uint16", "uint8", "bool"]


def _address(value: str) -> str:
    encode(["address"], [value])
    return to_checksum_address(value)


def _read(
    client: RpcClient,
    target: str,
    signature: str,
    outputs: list[str],
    block: str,
) -> tuple[Any, ...]:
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


def price_from_sqrt_price_x96(sqrt_price_x96: int) -> Fraction:
    """Return token1 per token0 as (sqrtPriceX96 / 2**96) ** 2."""
    if not isinstance(sqrt_price_x96, int) or isinstance(sqrt_price_x96, bool) or sqrt_price_x96 < 0:
        raise ValueError("sqrtPriceX96 must be a non-negative integer")
    if sqrt_price_x96 >= 2**160:
        raise ValueError("sqrtPriceX96 exceeds uint160")
    return Fraction(sqrt_price_x96 * sqrt_price_x96, 1 << 192)


def format_price(price: Fraction, places: int = 18) -> str:
    """Format a raw price with a fixed number of decimal places, rounded down."""
    if not isinstance(places, int) or isinstance(places, bool) or places < 0 or places > 36:
        raise ValueError("places must be an integer from 0 to 36")
    scale = 10**places
    scaled = price.numerator * scale // price.denominator
    whole, frac = divmod(scaled, scale)
    if places == 0:
        return str(whole)
    return f"{whole}.{frac:0{places}d}"


@dataclass(frozen=True)
class V3PoolState:
    """Snapshot of a Uniswap V3 style pool."""

    pool: str
    token0: str
    token1: str
    fee: int
    tick_spacing: int
    liquidity: int
    sqrt_price_x96: int
    tick: int
    observation_index: int
    observation_cardinality: int
    observation_cardinality_next: int
    fee_protocol: int
    unlocked: bool

    @property
    def price_token1_per_token0(self) -> Fraction:
        return price_from_sqrt_price_x96(self.sqrt_price_x96)

    def to_dict(self) -> dict[str, Any]:
        return {
            "pool": self.pool,
            "token0": self.token0,
            "token1": self.token1,
            "fee": self.fee,
            "tick_spacing": self.tick_spacing,
            "liquidity": self.liquidity,
            "sqrt_price_x96": self.sqrt_price_x96,
            "tick": self.tick,
            "observation_index": self.observation_index,
            "observation_cardinality": self.observation_cardinality,
            "observation_cardinality_next": self.observation_cardinality_next,
            "fee_protocol": self.fee_protocol,
            "unlocked": self.unlocked,
            "price_token1_per_token0": format_price(self.price_token1_per_token0),
        }


def get_v3_pool_state(
    client: RpcClient,
    pool: str,
    block: str | int = "latest",
) -> V3PoolState:
    """Read token0, token1, fee, tickSpacing, liquidity, and slot0."""
    target = _address(pool)
    tag = normalize_block_tag(block)
    (token0,) = _read(client, target, "token0()", ["address"], tag)
    (token1,) = _read(client, target, "token1()", ["address"], tag)
    (fee,) = _read(client, target, "fee()", ["uint24"], tag)
    (tick_spacing,) = _read(client, target, "tickSpacing()", ["int24"], tag)
    (liquidity,) = _read(client, target, "liquidity()", ["uint128"], tag)
    (
        sqrt_price_x96,
        tick,
        observation_index,
        observation_cardinality,
        observation_cardinality_next,
        fee_protocol,
        unlocked,
    ) = _read(client, target, "slot0()", SLOT0_TYPES, tag)
    return V3PoolState(
        pool=target,
        token0=to_checksum_address(token0),
        token1=to_checksum_address(token1),
        fee=fee,
        tick_spacing=tick_spacing,
        liquidity=liquidity,
        sqrt_price_x96=sqrt_price_x96,
        tick=tick,
        observation_index=observation_index,
        observation_cardinality=observation_cardinality,
        observation_cardinality_next=observation_cardinality_next,
        fee_protocol=fee_protocol,
        unlocked=unlocked,
    )
