"""Read recent ERC-20 or ERC-721 transfer events from a Base contract.

Usage:
    python examples/read_transfers.py
    python examples/read_transfers.py WETH --network base-sepolia --blocks 5
"""

from __future__ import annotations

import argparse
import json
import sys

from base_toolkit.balances import resolve_token
from base_toolkit.events import ERC20_TRANSFER, ERC721_TRANSFER, get_logs
from base_toolkit.rpc import RpcClient, RpcError


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("token", nargs="?", default="USDC", help="Known token symbol or contract address")
    parser.add_argument("--network", default="base")
    parser.add_argument("--blocks", type=int, default=2, help="Number of recent blocks to scan (1-100)")
    args = parser.parse_args(argv)
    if not 1 <= args.blocks <= 100:
        parser.error("--blocks must be between 1 and 100")
    try:
        client = RpcClient(args.network)
        token = resolve_token(client, args.token)
        latest = client.block_number()
        logs = get_logs(
            client,
            max(0, latest - args.blocks + 1),
            latest,
            address=token,
            topics=[ERC20_TRANSFER.topic],
            definitions=[ERC20_TRANSFER, ERC721_TRANSFER],
        )
    except (RpcError, ValueError, KeyError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    result = [
        {
            "block": log.block_number,
            "transaction": log.transaction_hash,
            "arguments": log.args,
            "removed": log.removed,
        }
        for log in logs
    ]
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
