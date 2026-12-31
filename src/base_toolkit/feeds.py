"""Read-only Chainlink aggregator price feed helpers for Base."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from base_toolkit.blocks import normalize_block_tag
from base_toolkit.checksum import to_checksum_address
from base_toolkit.codec import decode, encode, encode_call, hex_to_bytes
from base_toolkit.rpc import RpcClient, RpcError
from base_toolkit.units import format_units


def _address(value: str) -> str:
    encode(["address"], [value])
    return to_checksum_address(value)


def _read(client: RpcClient, target: str, signature: str, outputs: list[str], block: str) -> tuple[Any, ...]:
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


@dataclass(frozen=True)
class PriceFeed:
    """Latest Chainlink aggregator round. answer is a signed integer."""

    address: str
    description: str
    decimals: int
    version: int
    round_id: int
    answer: int
    started_at: int
    updated_at: int
    answered_in_round: int

    @property
    def formatted_answer(self) -> str:
        """Answer scaled by the feed decimals, preserving a leading minus sign."""
        sign = "-" if self.answer < 0 else ""
        return sign + format_units(abs(self.answer), self.decimals, strip_zeros=True)

    @property
    def round_complete(self) -> bool:
        """False when the latest round has not been answered or has no timestamp."""
        return self.updated_at > 0 and self.answered_in_round >= self.round_id and self.answer > 0

    def to_dict(self) -> dict[str, Any]:
        return dict(
            asdict(self),
            formatted_answer=self.formatted_answer,
            round_complete=self.round_complete,
        )


def is_stale(feed: PriceFeed, now: int, max_age_seconds: int) -> bool:
    """Return True when the feed is incomplete or older than max_age_seconds."""
    if not isinstance(now, int) or isinstance(now, bool) or now < 0:
        raise ValueError("now must be a non-negative unix timestamp")
    if not isinstance(max_age_seconds, int) or isinstance(max_age_seconds, bool) or max_age_seconds < 0:
        raise ValueError("max age must be a non-negative number of seconds")
    if not feed.round_complete:
        return True
    if feed.updated_at > now:
        return False
    return now - feed.updated_at > max_age_seconds


def get_price_feed(client: RpcClient, feed: str, block: str | int = "latest") -> PriceFeed:
    """Read description, decimals, version, and latestRoundData from an aggregator."""
    target = _address(feed)
    tag = normalize_block_tag(block)
    (description,) = _read(client, target, "description()", ["string"], tag)
    (decimals,) = _read(client, target, "decimals()", ["uint8"], tag)
    (version,) = _read(client, target, "version()", ["uint256"], tag)
    round_id, answer, started_at, updated_at, answered_in_round = _read(
        client,
        target,
        "latestRoundData()",
        ["uint80", "int256", "uint256", "uint256", "uint80"],
        tag,
    )
    return PriceFeed(
        target,
        description,
        decimals,
        version,
        round_id,
        answer,
        started_at,
        updated_at,
        answered_in_round,
    )
