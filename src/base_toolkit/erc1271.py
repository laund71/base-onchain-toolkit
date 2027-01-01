"""Read-only ERC-1271 contract signature checks.

Reference: https://eips.ethereum.org/EIPS/eip-1271

isValidSignature is called with eth_call. These helpers do not sign messages
or submit transactions.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from base_toolkit.blocks import normalize_block_tag
from base_toolkit.checksum import to_checksum_address
from base_toolkit.codec import decode, encode, encode_call, hex_to_bytes
from base_toolkit.rpc import RpcClient, RpcError

ERC1271_MAGIC_VALUE = "0x1626ba7e"
ERC1271_INVALID_VALUE = "0xffffffff"


def _address(value: str) -> str:
    encode(["address"], [value])
    return to_checksum_address(value)


def _bytes32(value: bytes | str) -> bytes:
    if isinstance(value, str):
        text = value[2:] if value.startswith("0x") else value
        if len(text) != 64:
            raise ValueError("hash must be 32 bytes")
        try:
            raw = bytes.fromhex(text)
        except ValueError as exc:
            raise ValueError("hash must be 32 bytes") from exc
    elif isinstance(value, (bytes, bytearray)):
        raw = bytes(value)
    else:
        raise TypeError("hash must be bytes or hex")
    if len(raw) != 32:
        raise ValueError("hash must be 32 bytes")
    return raw


def _signature(value: bytes | str) -> bytes:
    if isinstance(value, str):
        text = value[2:] if value.startswith("0x") else value
        if len(text) % 2:
            raise ValueError("signature must be whole bytes")
        try:
            return bytes.fromhex(text)
        except ValueError as exc:
            raise ValueError("signature must be hex") from exc
    if isinstance(value, (bytes, bytearray)):
        return bytes(value)
    raise TypeError("signature must be bytes or hex")


@dataclass(frozen=True)
class SignatureCheck:
    """Result of an ERC-1271 isValidSignature call."""

    contract: str
    digest: str
    magic_value: str
    valid: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "contract": self.contract,
            "digest": self.digest,
            "magic_value": self.magic_value,
            "valid": self.valid,
        }


def check_contract_signature(
    client: RpcClient,
    contract: str,
    digest: bytes | str,
    signature: bytes | str,
    block: str | int = "latest",
) -> SignatureCheck:
    """Call isValidSignature(bytes32,bytes) and compare the magic value."""
    target = _address(contract)
    digest_bytes = _bytes32(digest)
    signature_bytes = _signature(signature)
    try:
        raw = client.eth_call(
            target,
            encode_call("isValidSignature(bytes32,bytes)", [digest_bytes, signature_bytes]),
            normalize_block_tag(block),
        )
    except RpcError as exc:
        raise RpcError(f"isValidSignature(bytes32,bytes) read failed for {target}: {exc}") from exc
    try:
        payload = hex_to_bytes(raw)
        if not payload:
            raise ValueError("empty response")
        (magic,) = decode(["bytes4"], payload)
    except ValueError as exc:
        raise RpcError(f"invalid isValidSignature response from {target}: {exc}") from exc
    magic_hex = "0x" + bytes(magic).hex()
    return SignatureCheck(
        contract=target,
        digest="0x" + digest_bytes.hex(),
        magic_value=magic_hex,
        valid=magic_hex == ERC1271_MAGIC_VALUE,
    )
