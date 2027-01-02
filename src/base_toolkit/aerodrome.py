"""Read-only Aerodrome v2 stable and volatile pool lookups and quotes.

Aerodrome v2 uses uint256 reserves and two curve types. Pool metadata returns
decimal scaling factors (10 ** token decimals), not the decimal counts.
Quotes use eth_call and do not create or send swaps.
"""

from __future__ import annotations

from typing import Any, Sequence

from base_toolkit.blocks import normalize_block_tag
from base_toolkit.checksum import to_checksum_address
from base_toolkit.codec import decode, encode, encode_call, hex_to_bytes
from base_toolkit.rpc import RpcClient, RpcError

ZERO_ADDRESS = "0x" + "00" * 20
METADATA_TYPES = ["uint256", "uint256", "uint256", "uint256", "bool", "address", "address"]


def _address(value: str) -> str:
    encode(["address"], [value])
    return to_checksum_address(value)


def _read(client: RpcClient, target: str, signature: str, values: Sequence[Any], outputs: Sequence[str], block: str):
    try:
        raw = client.eth_call(target, encode_call(signature, values), block)
    except RpcError as exc:
        raise RpcError(f"{signature} read failed for {target}: {exc}") from exc
    try:
        return decode(list(outputs), hex_to_bytes(raw))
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


def find_aerodrome_pool(
    client: RpcClient,
    factory: str,
    token_a: str,
    token_b: str,
    stable: bool = False,
    block: str | int = "latest",
) -> str | None:
    """Find a pool through an Aerodrome v2 factory, or return None if absent."""
    factory = _address(factory)
    token_a = _address(token_a)
    token_b = _address(token_b)
    if token_a == token_b:
        raise ValueError("pool tokens must be different")
    if not isinstance(stable, bool):
        raise ValueError("stable must be a boolean")
    (pool,) = _read(
        client, factory, "getPool(address,address,bool)", [token_a, token_b, stable],
        ["address"], normalize_block_tag(block),
    )
    return None if pool == ZERO_ADDRESS else to_checksum_address(pool)


def minimum_output(amount_out: int, slippage_bps: int) -> int:
    """Return the minimum output for a slippage tolerance in basis points."""
    if not isinstance(amount_out, int) or isinstance(amount_out, bool) or not 0 <= amount_out < 2**256:
        raise ValueError("amount_out must be a uint256 integer")
    if not isinstance(slippage_bps, int) or isinstance(slippage_bps, bool) or not 0 <= slippage_bps <= 10000:
        raise ValueError("slippage_bps must be an integer between 0 and 10000")
    return amount_out * (10000 - slippage_bps) // 10000


def get_aerodrome_pool(
    client: RpcClient,
    pool: str,
    block: str | int = "latest",
    token_in: str | None = None,
    amount_in: int | None = None,
    slippage_bps: int = 50,
) -> dict[str, Any]:
    """Read an Aerodrome v2 pool and optionally quote an exact input amount."""
    target = _address(pool)
    if (token_in is None) != (amount_in is None):
        raise ValueError("token_in and amount_in must be provided together")
    minimum_output(0, slippage_bps)
    input_token = None
    if token_in is not None:
        input_token = _address(token_in)
        if not isinstance(amount_in, int) or isinstance(amount_in, bool) or not 0 < amount_in < 2**256:
            raise ValueError("amount_in must be a positive uint256 integer")
    tag = _pin(client, block)

    scale0, scale1, reserve0, reserve1, stable, token0, token1 = _read(
        client, target, "metadata()", [], METADATA_TYPES, tag
    )
    token0 = to_checksum_address(token0)
    token1 = to_checksum_address(token1)
    if token0 == ZERO_ADDRESS or token1 == ZERO_ADDRESS or token0 == token1:
        raise RpcError(f"invalid Aerodrome pool tokens for {target}")
    if scale0 == 0 or scale1 == 0:
        raise RpcError(f"invalid Aerodrome decimal scales for {target}")
    if input_token is not None and input_token not in {token0, token1}:
        raise ValueError("token_in is not a token in this pool")

    (factory,) = _read(client, target, "factory()", [], ["address"], tag)
    factory = to_checksum_address(factory)
    if factory == ZERO_ADDRESS:
        raise RpcError(f"Aerodrome pool {target} has no factory")
    (fee,) = _read(client, factory, "getFee(address,bool)", [target, stable], ["uint256"], tag)
    if fee > 10000:
        raise RpcError(f"invalid Aerodrome fee for {target}")

    result: dict[str, Any] = {
        "pool": target,
        "factory": factory,
        "token0": token0,
        "token1": token1,
        "decimal_scale0": scale0,
        "decimal_scale1": scale1,
        "reserve0": reserve0,
        "reserve1": reserve1,
        "stable": stable,
        "curve": "stable" if stable else "volatile",
        "fee_bps": fee,
        "block": tag,
    }
    if input_token is not None:
        (amount_out,) = _read(
            client, target, "getAmountOut(uint256,address)", [amount_in, input_token], ["uint256"], tag
        )
        result["quote"] = {
            "token_in": input_token,
            "token_out": token1 if input_token == token0 else token0,
            "amount_in": amount_in,
            "amount_out": amount_out,
            "slippage_bps": slippage_bps,
            "minimum_output": minimum_output(amount_out, slippage_bps),
        }
    return result
