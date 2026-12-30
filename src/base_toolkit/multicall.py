"""Multicall3 aggregate3 encoding, decoding, and read-only batched calls."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from base_toolkit.blocks import normalize_block_tag
from base_toolkit.checksum import to_checksum_address
from base_toolkit.codec import decode, decode_call, encode, encode_call, function_selector, hex_to_bytes
from base_toolkit.rpc import RpcClient, RpcError

MULTICALL3_ADDRESS = "0xcA11bde05977b3631167028862bE2a173976CA11"
AGGREGATE3_SIGNATURE = "aggregate3((address,bool,bytes)[])"
AGGREGATE3_SELECTOR = function_selector(AGGREGATE3_SIGNATURE)


@dataclass(frozen=True)
class Multicall3Call:
    """One subcall. When allow_failure is false, a failure reverts the whole batch."""

    target: str
    call_data: bytes | str = b""
    allow_failure: bool = False


@dataclass(frozen=True)
class Multicall3Result:
    """Result of one subcall; failed subcalls carry their revert data."""

    success: bool
    return_data: bytes

    def decode(self, types: Sequence[str]) -> tuple[Any, ...]:
        """Decode successful return data using the given ABI types."""
        if not self.success:
            raise MulticallError("cannot decode a failed Multicall3 subcall")
        return decode(types, self.return_data)


class MulticallError(RpcError):
    """Raised when a Multicall3 subcall fails unexpectedly."""


CallInput = Multicall3Call | tuple[str, bool, bytes | str] | Mapping[str, Any]


def _normalize(call: CallInput) -> Multicall3Call:
    if isinstance(call, Multicall3Call):
        item = call
    elif isinstance(call, tuple) and len(call) == 3:
        # Tuples follow the Solidity field order: (target, allowFailure, callData).
        item = Multicall3Call(target=call[0], allow_failure=call[1], call_data=call[2])
    elif isinstance(call, Mapping):
        unknown = set(call) - {"target", "call_data", "allow_failure"}
        if unknown or "target" not in call:
            raise ValueError("multicall objects require target and accept only call_data and allow_failure")
        item = Multicall3Call(
            target=call["target"],
            call_data=call.get("call_data", b""),
            allow_failure=call.get("allow_failure", False),
        )
    else:
        raise ValueError("invalid Multicall3 call")
    encode(["address", "bool"], [item.target, item.allow_failure])
    if isinstance(item.call_data, str):
        data = hex_to_bytes(item.call_data)
    elif isinstance(item.call_data, (bytes, bytearray)):
        data = bytes(item.call_data)
    else:
        raise ValueError("call_data must be bytes or 0x-prefixed hex")
    return Multicall3Call(to_checksum_address(item.target), data, item.allow_failure)


def _normalize_calls(calls: Sequence[CallInput]) -> list[Multicall3Call]:
    if isinstance(calls, (str, bytes, Mapping)) or not isinstance(calls, Sequence):
        raise ValueError("calls must be a sequence of Multicall3 calls")
    return [_normalize(call) for call in calls]


def _encode(calls: Sequence[Multicall3Call]) -> str:
    return encode_call(
        AGGREGATE3_SIGNATURE,
        [[(call.target, call.allow_failure, call.call_data) for call in calls]],
    )


def encode_aggregate3(calls: Sequence[CallInput]) -> str:
    """Encode aggregate3 calldata locally without sending a transaction."""
    return _encode(_normalize_calls(calls))


def decode_aggregate3_call(data: str) -> list[Multicall3Call]:
    """Decode previously encoded aggregate3 calldata."""
    (calls,) = decode_call(AGGREGATE3_SIGNATURE, data)
    return [
        Multicall3Call(to_checksum_address(target), bytes(call_data), allow_failure)
        for target, allow_failure, call_data in calls
    ]


def decode_aggregate3(data: bytes | str) -> list[Multicall3Result]:
    """Decode the (bool, bytes)[] returned by aggregate3."""
    (results,) = decode(["(bool,bytes)[]"], data)
    return [Multicall3Result(success, bytes(return_data)) for success, return_data in results]


def aggregate3(
    client: RpcClient,
    calls: Sequence[CallInput],
    block: str | int = "latest",
) -> list[Multicall3Result]:
    """Execute a batch of calls through a read-only eth_call to Multicall3.

    Results preserve input order. Failed subcalls with allow_failure are
    returned with success=False and their revert data.
    """
    normalized = _normalize_calls(calls)
    tag = normalize_block_tag(block)
    if client.network.chain_id not in (8453, 84532):
        raise ValueError("Multicall3 reads support only Base Mainnet and Base Sepolia")
    raw = client.eth_call(MULTICALL3_ADDRESS, _encode(normalized), tag)
    try:
        results = decode_aggregate3(raw)
    except ValueError as exc:
        raise RpcError(f"invalid Multicall3 response: {exc}") from exc
    if len(results) != len(normalized):
        raise RpcError("Multicall3 returned a different number of results than calls")
    for index, (call, result) in enumerate(zip(normalized, results)):
        if not result.success and not call.allow_failure:
            raise MulticallError(f"Multicall3 subcall {index} failed and did not allow failure")
    return results
