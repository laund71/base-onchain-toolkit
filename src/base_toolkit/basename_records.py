"""Read-only Basename text records, content hashes, and multi-coin addresses.

Follows ENS text records, ENSIP-7 contenthash, ENSIP-9 multi-coin addresses,
and ENSIP-11 EVM coin types. No content is fetched from IPFS or Swarm.
"""

from __future__ import annotations

import base64
from dataclasses import dataclass
from typing import Any, Sequence

from base_toolkit.basenames import REGISTRIES, ZERO_ADDRESS, namehash
from base_toolkit.blocks import normalize_block_tag
from base_toolkit.checksum import to_checksum_address
from base_toolkit.codec import decode, encode, encode_call, hex_to_bytes
from base_toolkit.rpc import RpcClient, RpcError

MAX_RECORDS = 32


def _address(value: str) -> str:
    encode(["address"], [value])
    return to_checksum_address(value)


def _read(client: RpcClient, target: str, signature: str, values: Sequence[Any], output: str, block: str) -> Any:
    try:
        raw = client.eth_call(target, encode_call(signature, values), block)
    except RpcError as exc:
        raise RpcError(f"{signature} read failed for {target}: {exc}") from exc
    try:
        return decode([output], hex_to_bytes(raw))[0]
    except ValueError as exc:
        raise RpcError(f"invalid {signature} response from {target}: {exc}") from exc


def evm_coin_type(chain_id: int) -> int:
    """Return the ENSIP-11 coin type, using 60 for Ethereum mainnet."""
    if not isinstance(chain_id, int) or isinstance(chain_id, bool) or not 0 < chain_id < 2**31:
        raise ValueError("chain id must be an integer between 1 and 2**31 - 1")
    if chain_id == 1:
        return 60
    return 0x80000000 | chain_id


def _varint(raw: bytes, offset: int) -> tuple[int, int]:
    value = 0
    for index in range(10):
        if offset >= len(raw):
            raise ValueError("truncated contenthash varint")
        byte = raw[offset]
        offset += 1
        if index == 9 and byte > 1:
            raise ValueError("contenthash varint is too large")
        value |= (byte & 0x7F) << (7 * index)
        if not byte & 0x80:
            if index > 0 and byte == 0:
                raise ValueError("non-canonical contenthash varint")
            return value, offset
    raise ValueError("contenthash varint is too large")


def decode_contenthash(data: bytes | str) -> dict[str, Any] | None:
    """Decode an ENSIP-7 content hash. Unknown protocols retain their raw bytes."""
    if isinstance(data, str):
        raw = hex_to_bytes(data)
    elif isinstance(data, (bytes, bytearray)):
        raw = bytes(data)
    else:
        raise ValueError("contenthash must be bytes or 0x-prefixed hex")
    if not raw:
        return None
    protocol, offset = _varint(raw, 0)
    result: dict[str, Any] = {
        "protocol": {0xE3: "ipfs", 0xE4: "bzz", 0xE5: "ipns"}.get(protocol, "unknown"),
        "protocol_code": protocol,
        "raw": "0x" + raw.hex(),
    }
    if protocol not in {0xE3, 0xE4}:
        result["uri"] = None
        return result

    cid = raw[offset:]
    version, offset = _varint(raw, offset)
    if version != 1:
        raise ValueError("contenthash CID must be version 1")
    content_type, offset = _varint(raw, offset)
    hash_code, offset = _varint(raw, offset)
    length, offset = _varint(raw, offset)
    if len(raw) - offset != length:
        raise ValueError("contenthash multihash length does not match its data")
    encoded = "b" + base64.b32encode(cid).decode("ascii").lower().rstrip("=")
    digest = raw[offset:]
    uri = f"{result['protocol']}://{encoded}"
    if protocol == 0xE4:
        uri = "bzz://" + digest.hex()
    result.update({
        "content_type": content_type,
        "hash_code": hash_code,
        "digest": "0x" + digest.hex(),
        "uri": uri,
    })
    return result


@dataclass(frozen=True)
class BasenameRecords:
    name: str
    node: str
    resolver: str | None
    text: dict[str, str | None]
    contenthash: dict[str, Any] | None
    addresses: dict[str, str | None]

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "node": self.node,
            "resolver": self.resolver,
            "text": dict(self.text),
            "contenthash": self.contenthash,
            "addresses": dict(self.addresses),
        }


def get_basename_records(
    client: RpcClient,
    name: str,
    keys: Sequence[str] = (),
    coin_types: Sequence[int] = (),
    content: bool = False,
    block: str | int = "latest",
) -> BasenameRecords:
    """Read selected records for a Basename through its registry resolver.

    Text keys are case-sensitive. Unset records are returned as None.
    EVM coin types are checksummed; other coin types are returned as hex bytes.
    """
    node = namehash(name)
    chain_id = client.network.chain_id
    if chain_id not in REGISTRIES:
        raise ValueError(f"Basenames are not configured for chain id {chain_id}")
    if isinstance(keys, (str, bytes)) or not isinstance(keys, (list, tuple)):
        raise ValueError("keys must be a list of text record names")
    if isinstance(coin_types, (str, bytes)) or not isinstance(coin_types, (list, tuple)):
        raise ValueError("coin_types must be a list of integers")
    if len(keys) > MAX_RECORDS or len(coin_types) > MAX_RECORDS:
        raise ValueError(f"at most {MAX_RECORDS} records of each kind can be read")
    for key in keys:
        if not isinstance(key, str) or not key:
            raise ValueError("text record keys must be non-empty strings")
    for coin in coin_types:
        if not isinstance(coin, int) or isinstance(coin, bool) or not 0 <= coin < 2**256:
            raise ValueError("coin type must be a uint256 integer")
    if not isinstance(content, bool):
        raise ValueError("content must be a boolean")
    keys = list(dict.fromkeys(keys))
    coin_types = list(dict.fromkeys(coin_types))
    tag = normalize_block_tag(block)
    normalized = name.strip().lower()

    registry = _address(REGISTRIES[chain_id])
    resolver = _read(client, registry, "resolver(bytes32)", [node], "address", tag)
    texts: dict[str, str | None] = {key: None for key in keys}
    addresses: dict[str, str | None] = {str(coin): None for coin in coin_types}
    contenthash = None
    if resolver.lower() == ZERO_ADDRESS:
        return BasenameRecords(normalized, "0x" + node.hex(), None, texts, None, addresses)
    resolver = to_checksum_address(resolver)

    for key in keys:
        value = _read(client, resolver, "text(bytes32,string)", [node, key], "string", tag)
        texts[key] = value or None
    if content:
        raw = _read(client, resolver, "contenthash(bytes32)", [node], "bytes", tag)
        try:
            contenthash = decode_contenthash(raw)
        except ValueError as exc:
            raise RpcError(f"invalid contenthash response from {resolver}: {exc}") from exc
    for coin in coin_types:
        raw = _read(client, resolver, "addr(bytes32,uint256)", [node, coin], "bytes", tag)
        if not raw:
            continue
        if coin == 60 or 0x80000000 <= coin <= 0xFFFFFFFF:
            if len(raw) != 20:
                raise RpcError(f"invalid EVM address record for coin type {coin}")
            if any(raw):
                addresses[str(coin)] = to_checksum_address("0x" + raw.hex())
        else:
            addresses[str(coin)] = "0x" + raw.hex()
    return BasenameRecords(normalized, "0x" + node.hex(), resolver, texts, contenthash, addresses)
