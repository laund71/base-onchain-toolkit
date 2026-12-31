"""Demonstrate vault math, Merkle proofs, and permit hashing offline.

This example never contacts a network.

Usage:
    python examples/offline_protocol_reads.py
"""

from __future__ import annotations

import json

from base_toolkit.keccak import keccak256
from base_toolkit.merkle import merkle_proof, merkle_root, verify_proof
from base_toolkit.permit import hash_permit
from base_toolkit.vaults import preview_assets_offline, preview_shares_offline

TOKEN = "0x" + "11" * 20
OWNER = "0x" + "22" * 20
SPENDER = "0x" + "33" * 20


def main() -> int:
    leaves = [keccak256(bytes([index])) for index in range(5)]
    root = merkle_root(leaves)
    proof = merkle_proof(leaves, 2)
    digest = hash_permit(
        token_name="USD Coin",
        version="2",
        chain_id=8453,
        verifying_contract=TOKEN,
        owner=OWNER,
        spender=SPENDER,
        value=1_000_000,
        nonce=0,
        deadline=1_800_000_000,
    )
    print(
        json.dumps(
            {
                "simulated": True,
                "vault_shares_for_100_assets": preview_shares_offline(100, 200, 100),
                "vault_assets_for_50_shares": preview_assets_offline(50, 200, 100),
                "merkle_root": "0x" + root.hex(),
                "merkle_proof_valid": verify_proof(leaves[2], proof, root),
                "permit_digest": "0x" + digest.hex(),
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
