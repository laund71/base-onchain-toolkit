import pytest

from base_toolkit.keccak import keccak256
from base_toolkit.merkle import hash_pair, merkle_proof, merkle_root, process_proof, verify_proof


def leaf(n: int) -> bytes:
    return keccak256(bytes([n]))


def test_hash_pair_is_commutative_and_sorted():
    a = leaf(1)
    b = leaf(2)
    assert hash_pair(a, b) == hash_pair(b, a)
    ordered = keccak256(a + b) if a < b else keccak256(b + a)
    assert hash_pair(a, b) == ordered


def test_proofs_verify_for_even_and_odd_trees():
    for count in (1, 2, 3, 4, 5, 8):
        leaves = [leaf(i) for i in range(count)]
        root = merkle_root(leaves)
        for index, item in enumerate(leaves):
            proof = merkle_proof(leaves, index)
            assert verify_proof(item, proof, root)
            assert process_proof(item, proof) == root
            assert verify_proof("0x" + item.hex(), ["0x" + node.hex() for node in proof], "0x" + root.hex())


def test_wrong_leaf_or_root_fails():
    leaves = [leaf(i) for i in range(4)]
    root = merkle_root(leaves)
    proof = merkle_proof(leaves, 1)
    assert verify_proof(leaf(1), proof, root)
    assert not verify_proof(leaf(9), proof, root)
    assert not verify_proof(leaf(1), proof, leaf(0))


def test_rejects_bad_lengths_and_indexes():
    with pytest.raises(ValueError, match="32 bytes"):
        hash_pair(b"short", leaf(1))
    with pytest.raises(ValueError):
        merkle_root([])
    with pytest.raises(ValueError, match="out of range"):
        merkle_proof([leaf(1)], 1)
    with pytest.raises(ValueError):
        process_proof(leaf(1), "not-a-proof")
