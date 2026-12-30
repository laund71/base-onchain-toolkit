"""Demonstrate token reads and Multicall3 using a local simulated RPC transport.

This example never contacts a network.

Usage:
    python examples/offline_token_reads.py
"""

from __future__ import annotations

import json
from typing import Any

from base_toolkit.codec import decode_call, encode, encode_call
from base_toolkit.defi import get_pair_reserves, get_token_metadata
from base_toolkit.multicall import (
    AGGREGATE3_SIGNATURE,
    MULTICALL3_ADDRESS,
    Multicall3Call,
    aggregate3,
    encode_aggregate3,
)
from base_toolkit.networks import BASE_MAINNET
from base_toolkit.rpc import RpcClient
from base_toolkit.units import format_units

USDC = BASE_MAINNET.token("USDC")
WETH = BASE_MAINNET.predeploy("WETH")
PAIR = "0x" + "33" * 20


def simulated_transport(url: str, payload: bytes, timeout: float) -> bytes:
    """Return fixed sample data for the calls made by this example."""
    request = json.loads(payload)
    if request["method"] != "eth_call":
        raise ValueError("example only supports eth_call")
    call = request["params"][0]
    target, data = call["to"].lower(), call["data"]
    pairs = {
        (USDC.lower(), encode_call("name()")): encode(["string"], ["USD Coin"]),
        (USDC.lower(), encode_call("symbol()")): encode(["string"], ["USDC"]),
        (USDC.lower(), encode_call("decimals()")): encode(["uint8"], [6]),
        (USDC.lower(), encode_call("totalSupply()")): encode(["uint256"], [1_000_000_000]),
        (PAIR.lower(), encode_call("token0()")): encode(["address"], [WETH]),
        (PAIR.lower(), encode_call("token1()")): encode(["address"], [USDC]),
        (PAIR.lower(), encode_call("getReserves()")): encode(
            ["uint112", "uint112", "uint32"], [2 * 10**18, 5_000_000_000, 1_700_000_000]
        ),
    }
    if target == MULTICALL3_ADDRESS.lower():
        (calls,) = decode_call(AGGREGATE3_SIGNATURE, data)
        results: list[tuple[bool, bytes]] = []
        for sub_target, allow_failure, sub_data in calls:
            value = pairs.get((sub_target.lower(), "0x" + sub_data.hex()))
            if value is None:
                if not allow_failure:
                    raise ValueError("simulated call reverted")
                results.append((False, b""))
            else:
                results.append((True, value))
        output = encode(["(bool,bytes)[]"], [results])
    else:
        output = pairs[(target, data)]
    response = {"jsonrpc": "2.0", "id": request["id"], "result": "0x" + output.hex()}
    return json.dumps(response).encode()


def main() -> int:
    client = RpcClient("base", transport=simulated_transport)
    token = get_token_metadata(client, USDC)
    pair = get_pair_reserves(client, PAIR)
    calls = [
        Multicall3Call(USDC, encode_call("decimals()")),
        Multicall3Call(USDC, encode_call("unsupported()"), allow_failure=True),
    ]
    results = aggregate3(client, calls)
    output: dict[str, Any] = {
        "simulated": True,
        "token": token.to_dict(),
        "pair": dict(
            pair.to_dict(),
            formatted_reserve0=format_units(pair.reserve0, 18, "WETH", strip_zeros=True),
            formatted_reserve1=format_units(pair.reserve1, token.decimals, "USDC", strip_zeros=True),
        ),
        "multicall_data": encode_aggregate3(calls),
        "multicall_results": [
            {"success": result.success, "return_data": "0x" + result.return_data.hex()}
            for result in results
        ],
    }
    print(json.dumps(output, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
