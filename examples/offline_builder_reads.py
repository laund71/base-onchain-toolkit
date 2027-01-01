"""Demonstrate personal-message hashing and raw V3 price math offline.

This example never contacts a network.

Usage:
    python examples/offline_builder_reads.py
"""

from __future__ import annotations

import json

from base_toolkit.messages import hash_personal_message_hex, personal_message_bytes
from base_toolkit.pools import format_price, price_from_sqrt_price_x96


def main() -> int:
    message = "hello"
    price = price_from_sqrt_price_x96(2**96)
    print(
        json.dumps(
            {
                "simulated": True,
                "personal_payload": "0x" + personal_message_bytes(message).hex(),
                "personal_digest": hash_personal_message_hex(message),
                "v3_price_at_q96": format_price(price),
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
