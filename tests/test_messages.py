import pytest

from base_toolkit.keccak import keccak256
from base_toolkit.messages import (
    hash_personal_message,
    hash_personal_message_hex,
    personal_message_bytes,
)


def test_hello_payload_uses_decimal_byte_length():
    assert personal_message_bytes("hello") == b"\x19Ethereum Signed Message:\n5hello"
    assert hash_personal_message("hello") == keccak256(b"\x19Ethereum Signed Message:\n5hello")
    assert hash_personal_message_hex("hello") == "0x" + hash_personal_message("hello").hex()


def test_empty_message_and_bytes_match_text():
    assert personal_message_bytes("") == b"\x19Ethereum Signed Message:\n0"
    assert personal_message_bytes(b"hello") == personal_message_bytes("hello")
    assert personal_message_bytes(bytearray(b"hello")) == personal_message_bytes("hello")


def test_unicode_length_counts_utf8_bytes():
    message = "caf\u00e9"
    raw = message.encode("utf-8")
    assert len(raw) == 5
    assert personal_message_bytes(message) == b"\x19Ethereum Signed Message:\n5" + raw
    assert personal_message_bytes("\u2603") == b"\x19Ethereum Signed Message:\n3" + "\u2603".encode("utf-8")


def test_rejects_non_message_types():
    with pytest.raises(TypeError, match="str or bytes"):
        personal_message_bytes(5)  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="str or bytes"):
        hash_personal_message(None)  # type: ignore[arg-type]
