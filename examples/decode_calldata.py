"""Encode and decode sample calldata locally without contacting a network.

Usage:
    python examples/decode_calldata.py
    python examples/decode_calldata.py 'transfer(address,uint256)' 0x...
"""

from __future__ import annotations

import json
import sys

from base_toolkit.codec import canonical_signature, decode_call, encode_call


def json_value(value):
    if isinstance(value, bytes):
        return "0x" + value.hex()
    raise TypeError(f"cannot serialize {type(value).__name__}")


def main(argv: list[str]) -> int:
    if len(argv) == 1:
        signature = "transfer(address to, uint256 amount)"
        data = encode_call(signature, ["0x" + "11" * 20, 1_000_000])
    elif len(argv) == 3:
        signature, data = argv[1], argv[2]
    else:
        print("usage: python examples/decode_calldata.py [signature calldata]", file=sys.stderr)
        return 2
    try:
        result = {
            "signature": canonical_signature(signature),
            "calldata": data,
            "arguments": decode_call(signature, data),
        }
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2, default=json_value))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
