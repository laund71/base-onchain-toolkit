import pytest

from base_toolkit.codec import (
    canonical_signature,
    canonical_type,
    decode,
    decode_call,
    decode_revert,
    encode,
    encode_call,
    function_selector,
    hex_to_bytes,
)

ADDRESS = "0x833589fcd6edb6e08f4c7c32d4f71b54bda02913"


def test_known_transfer_encoding():
    data = encode_call("transfer(address to, uint256 amount)", [ADDRESS, 1])
    assert data == (
        "0xa9059cbb"
        + "00" * 12
        + ADDRESS[2:]
        + format(1, "064x")
    )
    assert decode_call("transfer(address,uint256)", data) == (ADDRESS, 1)


def test_string_encoding_matches_solidity_layout():
    encoded = encode(["string"], ["abc"])
    assert encoded == (
        (32).to_bytes(32, "big")
        + (3).to_bytes(32, "big")
        + b"abc"
        + b"\x00" * 29
    )


@pytest.mark.parametrize(
    "kind,value",
    [
        ("uint8", 255),
        ("uint256", 2**256 - 1),
        ("int8", -128),
        ("int256", -(2**255)),
        ("int", -1),
        ("bool", True),
        ("address", ADDRESS),
        ("bytes1", b"\xff"),
        ("bytes32", bytes(range(32))),
        ("bytes", b""),
        ("bytes", b"x" * 32),
        ("string", ""),
        ("string", "Base ✓"),
        ("uint256[]", []),
        ("uint256[]", [1, 2, 3]),
        ("string[]", ["a", "", "ccc"]),
        ("uint16[2]", [4, 5]),
        ("string[2]", ["left", "right"]),
        ("uint8[][2]", [[1], [2, 3]]),
        ("(address,uint256)", (ADDRESS, 9)),
        ("(address,(string,bytes[])[])", (ADDRESS, [("hi", [b"\x01", b""])])),
        ("(uint256,string)[]", [(1, "one"), (2, "two")]),
        ("()", ()),
        ("()[]", [(), ()]),
    ],
)
def test_round_trip(kind, value):
    assert decode([kind], encode([kind], [value])) == (value,)


def test_aliases_and_nested_signatures():
    assert canonical_type("uint[2][]") == "uint256[2][]"
    assert canonical_signature("submit((address owner,int amount) order, bytes32 id)") == (
        "submit((address,int256),bytes32)"
    )
    assert function_selector("balanceOf(address)") == "0x70a08231"


@pytest.mark.parametrize(
    "kind",
    ["", "uint7", "uint0", "uint264", "uint08", "bytes0", "bytes33", "float", "uint256[0]", "(uint256", "uint256,", "address["],
)
def test_invalid_types(kind):
    with pytest.raises(ValueError):
        encode([kind], [0])


@pytest.mark.parametrize(
    "kind,value",
    [
        ("uint8", 256),
        ("uint8", -1),
        ("uint8", True),
        ("int8", 128),
        ("int8", -129),
        ("bool", 1),
        ("bytes2", b"a"),
        ("string", b"a"),
        ("address", "0x" + "0" * 39 + " "),
        ("uint8[2]", [1]),
    ],
)
def test_encoding_rejects_invalid_values(kind, value):
    with pytest.raises(ValueError):
        encode([kind], [value])


@pytest.mark.parametrize(
    "kind,data",
    [
        ("uint8", (256).to_bytes(32, "big")),
        ("int8", (255).to_bytes(32, "big")),
        ("bool", (2).to_bytes(32, "big")),
        ("address", (2**160).to_bytes(32, "big")),
        ("bytes1", b"a" * 32),
        ("string", (999).to_bytes(32, "big")),
        ("uint256[]", (32).to_bytes(32, "big") + (2**255).to_bytes(32, "big")),
        ("string", encode(["bytes"], [b"a"])[:-1] + b"\x01"),
        ("string", encode(["bytes"], [b"\xff"])),
        ("uint256", b"\x00"),
    ],
)
def test_decoding_rejects_malformed_data(kind, data):
    with pytest.raises(ValueError):
        decode([kind], data)


def test_decode_revert_variants():
    assert decode_revert("0x") == {"kind": "empty"}
    assert decode_revert(encode_call("Error(string)", ["denied"])) == {
        "kind": "error",
        "message": "denied",
    }
    assert decode_revert(encode_call("Panic(uint256)", [17])) == {"kind": "panic", "code": 17}
    assert decode_revert("0xdeadbeef01") == {
        "kind": "custom",
        "selector": "0xdeadbeef",
        "data": "0x01",
    }


def test_call_and_hex_validation():
    with pytest.raises(ValueError):
        decode_call("transfer(address,uint256)", encode_call("balanceOf(address)", [ADDRESS]))
    with pytest.raises(ValueError):
        encode(["uint256"], [])
    for value in ["0x1", "1234", "0x00 11", "0xzz"]:
        with pytest.raises(ValueError):
            hex_to_bytes(value)
