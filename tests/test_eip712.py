import copy

import pytest

from base_toolkit import eip712
from base_toolkit.keccak import keccak256

# Canonical example and vectors from https://github.com/ethereum/EIPs/blob/master/assets/eip-712/Example.js
MAIL = {
    "types": {
        "EIP712Domain": [
            {"name": "name", "type": "string"},
            {"name": "version", "type": "string"},
            {"name": "chainId", "type": "uint256"},
            {"name": "verifyingContract", "type": "address"},
        ],
        "Person": [
            {"name": "name", "type": "string"},
            {"name": "wallet", "type": "address"},
        ],
        "Mail": [
            {"name": "from", "type": "Person"},
            {"name": "to", "type": "Person"},
            {"name": "contents", "type": "string"},
        ],
    },
    "primaryType": "Mail",
    "domain": {
        "name": "Ether Mail",
        "version": "1",
        "chainId": 1,
        "verifyingContract": "0xCcCCccccCCCCcCCCCCCcCcCccCcCCCcCcccccccC",
    },
    "message": {
        "from": {"name": "Cow", "wallet": "0xCD2a3d9F938E13CD947Ec05AbC7FE734Df8DD826"},
        "to": {"name": "Bob", "wallet": "0xbBbBBBBbbBBBbbbBbbBbbbbBBbBbbbbBbBbbBBbB"},
        "contents": "Hello, Bob!",
    },
}


def word(value: int) -> bytes:
    return value.to_bytes(32, "big", signed=value < 0)


def single(kind: str, value):
    return eip712.encode_data("S", {"x": value}, {"S": [{"name": "x", "type": kind}]})


def test_canonical_ether_mail_vectors() -> None:
    types, message = MAIL["types"], MAIL["message"]
    assert eip712.encode_type("Mail", types) == (
        "Mail(Person from,Person to,string contents)Person(string name,address wallet)"
    )
    assert eip712.hash_type("Mail", types).hex() == (
        "a0cedeb2dc280ba39b857546d74f5549c3a1d7bdc2dd96bf881f76108e23dac2"
    )
    assert eip712.hash_struct("Mail", message, types).hex() == (
        "c52c0ee5d84264471806290a3f2c4cecfc5490626bf912d01f240d7a274b371e"
    )
    assert eip712.domain_separator(MAIL["domain"], types).hex() == (
        "f2cee375fa42b42143804025fc449deafd50cc031ca257e0b194a650a912090f"
    )
    assert eip712.domain_separator(MAIL["domain"]) == eip712.domain_separator(MAIL["domain"], types)
    assert eip712.hash_typed_data(MAIL).hex() == (
        "be609aee343fb3c4b28e1df9e632fca64fcfaede20f02e86244efddf30957bd2"
    )


def test_atomic_dynamic_and_integer_encodings() -> None:
    assert single("uint8", 255) == word(255)
    assert single("uint256", "123") == word(123)
    assert single("uint256", "0x10") == word(16)
    assert single("int8", -1) == bytes([255]) * 32
    assert single("bool", True) == word(1)
    assert single("address", "0x" + "ab" * 20) == bytes(12) + bytes.fromhex("ab" * 20)
    assert single("bytes2", b"ab") == b"ab" + bytes(30)
    assert single("bytes2", "0x6162") == b"ab" + bytes(30)
    assert single("bytes", "0x0102") == keccak256(bytes([1, 2]))
    assert single("string", "héllo") == keccak256("héllo".encode())


def test_arrays_and_multidimensional_order() -> None:
    assert single("uint256[]", []) == keccak256(b"")
    assert single("uint256[]", [1, 2]) == keccak256(word(1) + word(2))
    assert single("string[2]", ["a", "b"]) == keccak256(keccak256(b"a") + keccak256(b"b"))
    # uint8[2][3] is three arrays of two elements.
    rows = [[1, 2], [3, 4], [5, 6]]
    assert single("uint8[2][3]", rows) == keccak256(
        b"".join(keccak256(word(row[0]) + word(row[1])) for row in rows)
    )
    with pytest.raises(ValueError, match="requires"):
        single("uint8[2]", [1])


def test_nested_sorted_recursive_and_shared_structs() -> None:
    types = {
        "Root": [
            {"name": "z", "type": "Zeta[]"},
            {"name": "a", "type": "Alpha"},
        ],
        "Zeta": [{"name": "children", "type": "Zeta[]"}],
        "Alpha": [{"name": "value", "type": "uint256"}],
        "Unused": [{"name": "value", "type": "bool"}],
    }
    assert eip712.encode_type("Root", types) == (
        "Root(Zeta[] z,Alpha a)Alpha(uint256 value)Zeta(Zeta[] children)"
    )
    leaf = {"value": 1}
    first = eip712.hash_struct("Root", {"z": [{"children": []}], "a": leaf}, types)
    inner = keccak256(keccak256(b"Zeta(Zeta[] children)") + keccak256(b""))
    alpha = keccak256(keccak256(b"Alpha(uint256 value)") + word(1))
    expected = keccak256(
        keccak256(eip712.encode_type("Root", types).encode()) + keccak256(inner) + alpha
    )
    assert first == expected

    shared = {"name": "Cow", "wallet": MAIL["message"]["from"]["wallet"]}
    data = {"from": shared, "to": shared, "contents": "same"}
    assert len(eip712.hash_struct("Mail", data, MAIL["types"])) == 32

    cycle: dict = {"children": []}
    cycle["children"].append(cycle)
    with pytest.raises(ValueError, match="cycle"):
        eip712.hash_struct("Zeta", cycle, types)


def test_domain_and_message_changes_affect_digest() -> None:
    original = eip712.hash_typed_data(MAIL)
    changed = copy.deepcopy(MAIL)
    changed["domain"]["chainId"] = 8453
    assert eip712.hash_typed_data(changed) != original
    changed = copy.deepcopy(MAIL)
    changed["message"]["contents"] = "Hello, Alice!"
    assert eip712.hash_typed_data(changed) != original

    domain = {"chainId": 84532, "salt": "0x" + "01" * 32}
    assert eip712.domain_separator(domain) == keccak256(
        keccak256(b"EIP712Domain(uint256 chainId,bytes32 salt)") + word(84532) + bytes([1]) * 32
    )


@pytest.mark.parametrize(
    ("kind", "value"),
    [
        ("uint8", 256),
        ("uint8", -1),
        ("uint256", True),
        ("int8", -129),
        ("uint256", 1.0),
        ("uint", 1),
        ("uint7", 1),
        ("address", "0x1234"),
        ("bool", 1),
        ("string", b"text"),
        ("bytes", "0x1"),
        ("bytes32", b"short"),
        ("bytes33", b""),
        ("uint256[0]", []),
        ("Missing", {}),
    ],
)
def test_invalid_values_and_types(kind: str, value) -> None:
    with pytest.raises(ValueError):
        single(kind, value)


def test_invalid_structs_and_payloads() -> None:
    types = MAIL["types"]
    with pytest.raises(ValueError, match="missing"):
        eip712.hash_struct("Mail", {"contents": "x"}, types)
    with pytest.raises(ValueError, match="unexpected"):
        eip712.hash_struct("Person", dict(MAIL["message"]["from"], extra=1), types)
    with pytest.raises(ValueError, match="duplicate"):
        eip712.encode_type("S", {"S": [{"name": "x", "type": "bool"}, {"name": "x", "type": "bool"}]})
    with pytest.raises(ValueError, match="conflicts"):
        eip712.encode_type("address", {"address": []})
    with pytest.raises(ValueError, match="missing"):
        eip712.hash_typed_data({"types": types})
    with pytest.raises(ValueError, match="unknown"):
        eip712.domain_separator({"unknown": 1})
    with pytest.raises(ValueError):
        eip712.combine_hashes(b"short", bytes(32))
    changed = copy.deepcopy(MAIL)
    changed["primaryType"] = "EIP712Domain"
    with pytest.raises(ValueError, match="primaryType"):
        eip712.hash_typed_data(changed)
