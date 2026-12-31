"""Offline Merkle proof verification compatible with OpenZeppelin's sorted pairs."""

from __future__ import annotations

from typing import Iterable, Sequence

from base_toolkit.codec import hex_to_bytes
from base_toolkit.keccak import keccak256


def _bytes32(value: bytes | str, label: str) -> bytes:
    if isinstance(value, str):
        raw = hex_to_bytes(value)
    elif isinstance(value, bytes):
        raw = value
    else:
        raise ValueError(f"{label} must be bytes or 0x-prefixed hex")
    if len(raw) != 32:
        raise ValueError(f"{label} must be 32 bytes")
    return raw


def hash_pair(left: bytes | str, right: bytes | str) -> bytes:
    """Hash two nodes in sorted order, matching OpenZeppelin MerkleProof."""
    a = _bytes32(left, "left node")
    b = _bytes32(right, "right node")
    return keccak256(a + b) if a < b else keccak256(b + a)


def process_proof(leaf: bytes | str, proof: Sequence[bytes | str]) -> bytes:
    """Fold a leaf through a proof and return the computed root."""
    computed = _bytes32(leaf, "leaf")
    if isinstance(proof, (str, bytes)) or not isinstance(proof, Iterable):
        raise ValueError("proof must be a sequence of 32-byte nodes")
    for index, node in enumerate(proof):
        computed = hash_pair(computed, _bytes32(node, f"proof node {index}"))
    return computed


def verify_proof(leaf: bytes | str, proof: Sequence[bytes | str], root: bytes | str) -> bool:
    """Return True when the proof reconstructs root from leaf."""
    return process_proof(leaf, proof) == _bytes32(root, "root")


def merkle_root(leaves: Sequence[bytes | str]) -> bytes:
    """Build a sorted-pair Merkle root from leaves.

    Odd nodes at a level are promoted unchanged. An empty list is rejected.
    Leaf order is preserved; this does not sort the leaves themselves.
    """
    if isinstance(leaves, (str, bytes)) or not isinstance(leaves, Sequence) or not leaves:
        raise ValueError("leaves must be a non-empty sequence of 32-byte values")
    level = [_bytes32(leaf, f"leaf {index}") for index, leaf in enumerate(leaves)]
    while len(level) > 1:
        nxt: list[bytes] = []
        for index in range(0, len(level), 2):
            if index + 1 == len(level):
                nxt.append(level[index])
            else:
                nxt.append(hash_pair(level[index], level[index + 1]))
        level = nxt
    return level[0]


def merkle_proof(leaves: Sequence[bytes | str], index: int) -> list[bytes]:
    """Return the sibling proof for leaves[index] in the tree built by merkle_root."""
    if isinstance(leaves, (str, bytes)) or not isinstance(leaves, Sequence) or not leaves:
        raise ValueError("leaves must be a non-empty sequence of 32-byte values")
    if not isinstance(index, int) or isinstance(index, bool) or not 0 <= index < len(leaves):
        raise ValueError("leaf index is out of range")
    level = [_bytes32(leaf, f"leaf {position}") for position, leaf in enumerate(leaves)]
    proof: list[bytes] = []
    cursor = index
    while len(level) > 1:
        sibling = cursor ^ 1
        if sibling < len(level):
            proof.append(level[sibling])
        nxt: list[bytes] = []
        for position in range(0, len(level), 2):
            if position + 1 == len(level):
                nxt.append(level[position])
            else:
                nxt.append(hash_pair(level[position], level[position + 1]))
        level = nxt
        cursor //= 2
    return proof
