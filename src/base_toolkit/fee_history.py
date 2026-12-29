"""Read-only chain verification and EIP-1559 fee history."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Sequence

from base_toolkit.blocks import normalize_block_tag
from base_toolkit.rpc import RpcClient, RpcError


def _quantity(value: Any, label: str) -> int:
    if not isinstance(value, str) or not value.startswith("0x") or len(value) < 3:
        raise RpcError(f"invalid {label}")
    body = value[2:]
    if any(char not in "0123456789abcdefABCDEF" for char in body):
        raise RpcError(f"invalid {label}")
    return int(body, 16)


@dataclass(frozen=True)
class ChainCheck:
    network: str
    expected_chain_id: int
    actual_chain_id: int
    client_version: str | None

    @property
    def matches(self) -> bool:
        return self.expected_chain_id == self.actual_chain_id


def check_chain(client: RpcClient, *, strict: bool = True, include_client_version: bool = False) -> ChainCheck:
    """Compare the RPC endpoint's chain id with the configured Base network."""
    actual = _quantity(client.call("eth_chainId"), "eth_chainId result")
    expected = client.network.chain_id
    if strict and actual != expected:
        raise RpcError(f"chain id mismatch for {client.network.name}: expected {expected}, got {actual}")
    version = None
    if include_client_version:
        version = client.call("web3_clientVersion")
        if not isinstance(version, str):
            raise RpcError("web3_clientVersion did not return a string")
    return ChainCheck(client.network.name, expected, actual, version)


@dataclass(frozen=True)
class FeeHistory:
    oldest_block: int
    base_fees: tuple[int, ...]
    gas_used_ratios: tuple[float, ...]
    reward_percentiles: tuple[float, ...]
    rewards: tuple[tuple[int, ...], ...]

    @property
    def next_base_fee(self) -> int:
        """Base fee predicted for the block after the newest returned block."""
        return self.base_fees[-1]

    def suggest_fees(self, base_fee_multiplier: int = 2) -> dict[str, int]:
        """Suggest maxPriorityFeePerGas and maxFeePerGas for an EIP-1559 call.

        The priority fee is the median across blocks for the highest requested
        percentile, or zero when no percentiles were requested. The maximum fee
        allows the next base fee to grow by base_fee_multiplier.
        """
        if not isinstance(base_fee_multiplier, int) or isinstance(base_fee_multiplier, bool) or base_fee_multiplier < 1:
            raise ValueError("base fee multiplier must be a positive integer")
        priority = 0
        if self.reward_percentiles:
            column = sorted(row[-1] for row in self.rewards)
            middle = len(column) // 2
            priority = column[middle] if len(column) % 2 else (column[middle - 1] + column[middle]) // 2
        return {
            "max_priority_fee_per_gas": priority,
            "max_fee_per_gas": self.next_base_fee * base_fee_multiplier + priority,
        }


def get_fee_history(
    client: RpcClient,
    block_count: int = 5,
    newest_block: str | int = "latest",
    reward_percentiles: Sequence[float] = (10, 50, 90),
) -> FeeHistory:
    """Read historical base fees, gas usage, and priority fee percentiles."""
    if not isinstance(block_count, int) or isinstance(block_count, bool) or not 1 <= block_count <= 1024:
        raise ValueError("block count must be between 1 and 1024")
    if isinstance(reward_percentiles, (str, bytes)) or not isinstance(reward_percentiles, Sequence):
        raise ValueError("reward percentiles must be a sequence")
    percentiles: list[float] = []
    for value in reward_percentiles:
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not 0 <= value <= 100:
            raise ValueError("reward percentiles must be numbers between 0 and 100")
        if percentiles and value <= percentiles[-1]:
            raise ValueError("reward percentiles must be strictly increasing")
        percentiles.append(value)

    raw = client.call(
        "eth_feeHistory",
        [hex(block_count), normalize_block_tag(newest_block), percentiles],
    )
    if not isinstance(raw, dict):
        raise RpcError("eth_feeHistory did not return an object")
    oldest = _quantity(raw.get("oldestBlock"), "oldestBlock")
    base = raw.get("baseFeePerGas")
    ratios = raw.get("gasUsedRatio")
    rewards = raw.get("reward")
    if not isinstance(base, list) or not isinstance(ratios, list):
        raise RpcError("eth_feeHistory is missing base fees or gas usage")
    if not ratios or len(ratios) > block_count or len(base) != len(ratios) + 1:
        raise RpcError("eth_feeHistory returned inconsistent block counts")
    base_fees = tuple(_quantity(value, "baseFeePerGas") for value in base)
    for ratio in ratios:
        if isinstance(ratio, bool) or not isinstance(ratio, (int, float)) or not math.isfinite(ratio) or ratio < 0:
            raise RpcError("invalid gasUsedRatio")

    if rewards is None and not percentiles:
        rewards = []
    if not isinstance(rewards, list):
        raise RpcError("eth_feeHistory is missing priority fee rewards")
    if not percentiles and not rewards:
        parsed_rewards: tuple[tuple[int, ...], ...] = tuple(() for _ in ratios)
    else:
        if len(rewards) != len(ratios):
            raise RpcError("eth_feeHistory rewards do not match block count")
        rows = []
        for row in rewards:
            if not isinstance(row, list) or len(row) != len(percentiles):
                raise RpcError("eth_feeHistory rewards do not match requested percentiles")
            rows.append(tuple(_quantity(value, "priority fee reward") for value in row))
        parsed_rewards = tuple(rows)

    return FeeHistory(
        oldest_block=oldest,
        base_fees=base_fees,
        gas_used_ratios=tuple(float(ratio) for ratio in ratios),
        reward_percentiles=tuple(float(value) for value in percentiles),
        rewards=parsed_rewards,
    )
