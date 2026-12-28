"""Print the EIP-55 checksum form of an address.

Usage:
    python examples/checksum_address.py 0x5810557e386229a169c330e99a032952f468dc49
"""

from __future__ import annotations

import sys

from base_toolkit.checksum import to_checksum_address


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: python examples/checksum_address.py <address>", file=sys.stderr)
        return 2
    try:
        print(to_checksum_address(argv[1]))
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
