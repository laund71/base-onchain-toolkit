"""Hash sample EIP-712 data and parse a sample SIWE message offline.

Usage:
    python examples/offline_messages.py
"""

from __future__ import annotations

import json

from base_toolkit.eip712 import domain_separator, hash_struct, hash_typed_data
from base_toolkit.siwe import is_base_chain, parse_siwe

ADDRESS = "0xC02aaA39b223FE8D0A0e5C4F27eAD9083C756Cc2"


def build_typed_data() -> dict:
    return {
        "types": {
            "EIP712Domain": [
                {"name": "name", "type": "string"},
                {"name": "version", "type": "string"},
                {"name": "chainId", "type": "uint256"},
            ],
            "Note": [
                {"name": "author", "type": "address"},
                {"name": "contents", "type": "string"},
                {"name": "tags", "type": "string[]"},
            ],
        },
        "primaryType": "Note",
        "domain": {"name": "Base Toolkit", "version": "1", "chainId": 8453},
        "message": {"author": ADDRESS, "contents": "Hello, Base!", "tags": ["demo"]},
    }


def build_siwe_message() -> str:
    return "\n".join([
        "example.com wants you to sign in with your Ethereum account:",
        ADDRESS,
        "",
        "Sign in to the demonstration.",
        "",
        "URI: https://example.com/login",
        "Version: 1",
        "Chain ID: 8453",
        "Nonce: abcdefgh",
        "Issued At: 2021-09-30T16:25:24Z",
    ])


def main() -> int:
    typed = build_typed_data()
    message = parse_siwe(build_siwe_message())
    result = {
        "domain_separator": "0x" + domain_separator(typed["domain"], typed["types"]).hex(),
        "message_hash": "0x" + hash_struct("Note", typed["message"], typed["types"]).hex(),
        "digest": "0x" + hash_typed_data(typed).hex(),
        "siwe": dict(message.to_dict(), is_base_chain=is_base_chain(message)),
    }
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
