"""Read-only ERC-5267 EIP-712 domain lookups.

Reference: https://eips.ethereum.org/EIPS/eip-5267

eip712Domain is a view call. These helpers do not sign typed data.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from base_toolkit.blocks import normalize_block_tag
from base_toolkit.checksum import to_checksum_address
from base_toolkit.codec import decode, encode, encode_call, hex_to_bytes
from base_toolkit.rpc import RpcClient, RpcError

DOMAIN_TYPES = ["bytes1", "string", "string", "uint256", "address", "bytes32", "uint256[]"]

FIELD_NAME = 0x01
FIELD_VERSION = 0x02
FIELD_CHAIN_ID = 0x04
FIELD_VERIFYING_CONTRACT = 0x08
FIELD_SALT = 0x10


def _address(value: str) -> str:
    encode(["address"], [value])
    return to_checksum_address(value)


def decode_domain_fields(fields: bytes | str | int) -> dict[str, bool]:
    """Decode the ERC-5267 fields bitmask."""
    if isinstance(fields, str):
        text = fields[2:] if fields.startswith("0x") else fields
        if len(text) != 2:
            raise ValueError("fields must be one byte")
        value = int(text, 16)
    elif isinstance(fields, (bytes, bytearray)):
        if len(fields) != 1:
            raise ValueError("fields must be one byte")
        value = fields[0]
    elif isinstance(fields, int) and not isinstance(fields, bool):
        value = fields
    else:
        raise TypeError("fields must be bytes, hex, or int")
    if value < 0 or value > 0xFF:
        raise ValueError("fields must fit in one byte")
    return {
        "name": bool(value & FIELD_NAME),
        "version": bool(value & FIELD_VERSION),
        "chain_id": bool(value & FIELD_CHAIN_ID),
        "verifying_contract": bool(value & FIELD_VERIFYING_CONTRACT),
        "salt": bool(value & FIELD_SALT),
    }


@dataclass(frozen=True)
class Eip712Domain:
    """Domain returned by ERC-5267 eip712Domain()."""

    contract: str
    fields: str
    name: str
    version: str
    chain_id: int
    verifying_contract: str
    salt: str
    extensions: tuple[int, ...]

    @property
    def present(self) -> dict[str, bool]:
        return decode_domain_fields(self.fields)

    def to_dict(self) -> dict[str, Any]:
        return {
            "contract": self.contract,
            "fields": self.fields,
            "present": self.present,
            "name": self.name,
            "version": self.version,
            "chain_id": self.chain_id,
            "verifying_contract": self.verifying_contract,
            "salt": self.salt,
            "extensions": list(self.extensions),
        }


def get_eip712_domain(
    client: RpcClient,
    contract: str,
    block: str | int = "latest",
) -> Eip712Domain:
    """Read eip712Domain() from an ERC-5267 contract."""
    target = _address(contract)
    try:
        raw = client.eth_call(target, encode_call("eip712Domain()"), normalize_block_tag(block))
    except RpcError as exc:
        raise RpcError(f"eip712Domain() read failed for {target}: {exc}") from exc
    try:
        payload = hex_to_bytes(raw)
        if not payload:
            raise ValueError("empty response")
        fields, name, version, chain_id, verifying_contract, salt, extensions = decode(DOMAIN_TYPES, payload)
    except ValueError as exc:
        raise RpcError(f"invalid eip712Domain() response from {target}: {exc}") from exc
    if not isinstance(fields, (bytes, bytearray)) or len(fields) != 1:
        raise RpcError(f"invalid eip712Domain() response from {target}: fields must be one byte")
    return Eip712Domain(
        contract=target,
        fields="0x" + bytes(fields).hex(),
        name=name,
        version=version,
        chain_id=chain_id,
        verifying_contract=to_checksum_address(verifying_contract),
        salt="0x" + bytes(salt).hex(),
        extensions=tuple(extensions),
    )
