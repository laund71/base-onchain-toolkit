"""Print the latest Base Mainnet block summary.

Usage:
    python examples/read_block.py
"""

from __future__ import annotations

import json

from base_toolkit.blocks import get_block
from base_toolkit.rpc import RpcClient


def main() -> int:
    client = RpcClient("base")
    block = get_block(client, "latest")
    print(
        json.dumps(
            {
                "number": block.number,
                "hash": block.hash,
                "timestamp": block.timestamp,
                "transaction_count": block.transaction_count,
                "base_fee_per_gas": block.base_fee_per_gas,
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
