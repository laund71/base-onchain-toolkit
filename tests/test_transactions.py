import pytest

from base_toolkit.rlp import bytes_int, decode_rlp, encode_rlp
from base_toolkit.transactions import decode_raw_transaction

TO = bytes.fromhex("11" * 20)


@pytest.mark.parametrize(
    "value,encoded",
    [
        (b"dog", "83646f67"),
        ([b"cat", b"dog"], "c88363617483646f67"),
        (b"", "80"),
        (0, "80"),
        ([], "c0"),
        (15, "0f"),
        (1024, "820400"),
        ([b"", [b""], [b"", [b""]]], "c780c180c380c180"),
    ],
)
def test_rlp_vectors(value, encoded):
    assert encode_rlp(value).hex() == encoded
    assert encode_rlp(decode_rlp(bytes.fromhex(encoded))).hex() == encoded


@pytest.mark.parametrize("length", [1, 55, 56, 255, 256, 65536])
def test_rlp_length_boundaries(length):
    value = b"\xff" * length
    assert decode_rlp(encode_rlp(value)) == value
    assert decode_rlp(encode_rlp([value])) == [value]


@pytest.mark.parametrize("encoded", ["", "8300", "8100", "b80101", "c200", "c281", "c0c0", "b800", "b90200"])
def test_invalid_rlp(encoded):
    with pytest.raises(ValueError):
        decode_rlp(bytes.fromhex(encoded))


def test_rlp_encoding_and_integer_validation():
    for value in [-1, True, "text", None]:
        with pytest.raises(ValueError):
            encode_rlp(value)
    with pytest.raises(ValueError):
        bytes_int(b"\x00\x01")


def test_legacy_transactions():
    base = [3, 10, 21000, TO, 5, b""]
    unsigned = decode_raw_transaction(encode_rlp(base))
    assert unsigned["signed"] is False
    assert unsigned["chain_id"] is None
    assert unsigned["to"] == "0x" + TO.hex()

    eip155 = decode_raw_transaction(encode_rlp(base + [8453, 0, 0]))
    assert not eip155["signed"]
    assert eip155["chain_id"] == 8453

    signed = decode_raw_transaction(encode_rlp(base + [8453 * 2 + 35, 10, 11]))
    assert signed["signed"]
    assert signed["chain_id"] == 8453

    old = decode_raw_transaction(encode_rlp(base + [27, 10, 11]))
    assert old["signed"] and old["chain_id"] is None

    creation = decode_raw_transaction(encode_rlp([0, 1, 100000, b"", 0, b"\x60\x00\x60\x00"]))
    assert creation["to"] is None
    assert creation["selector"] is None


ACCESS = [[TO, [b"\x01" * 32]]]
COMMON = [8453, 1, 2, 3, 100000, TO, 0, bytes.fromhex("a9059cbb"), ACCESS]
CASES = [
    (1, [8453, 1, 2, 100000, TO, 0, bytes.fromhex("a9059cbb"), ACCESS]),
    (2, COMMON),
    (3, COMMON + [8, [b"\x01" * 32]]),
    (4, COMMON + [[[8453, TO, 0, 1, 10, 11]]]),
]


@pytest.mark.parametrize("kind,fields", CASES)
@pytest.mark.parametrize("signed", [False, True])
def test_typed_transactions(kind, fields, signed):
    raw = bytes([kind]) + encode_rlp(fields + ([1, 123, 456] if signed else []))
    result = decode_raw_transaction("0x" + raw.hex())
    assert result["type"] == kind
    assert result["signed"] is signed
    assert result["chain_id"] == 8453
    assert result["selector"] == "0xa9059cbb"
    assert result["access_list"] == [{"address": "0x" + TO.hex(), "storage_keys": ["0x" + "01" * 32]}]
    if signed:
        assert result["signature"] == {"y_parity": 1, "r": 123, "s": 456}


@pytest.mark.parametrize(
    "raw",
    [
        b"",
        b"\x02",
        b"\x7e" + encode_rlp([]),
        b"\x80",
        b"\x02" + encode_rlp(COMMON + [2, 1, 1]),
        b"\x02" + encode_rlp(COMMON[:5] + [b"\x01"] + COMMON[6:]),
        b"\x03" + encode_rlp(COMMON + [8, []]),
        b"\x04" + encode_rlp(COMMON + [[]]),
    ],
)
def test_invalid_transactions(raw):
    with pytest.raises(ValueError):
        decode_raw_transaction(raw)
