"""Read-only Basename resolution on Base.

Contract addresses come from the official Basenames repository:
https://github.com/base/basenames

Reverse-node construction follows OnchainKit's convertReverseNodeToBytes,
which uses the ENSIP-11 coin type for Base chains.
"""

from __future__ import annotations

from dataclasses import dataclass

from base_toolkit.abi import decode_string, decode_uint256, normalize_address
from base_toolkit.keccak import keccak256
from base_toolkit.rpc import RpcClient, RpcError

SELECTOR_RESOLVER = "0178b8bf"
SELECTOR_ADDR = "3b3b57de"
SELECTOR_NAME = "691f3431"

ZERO_ADDRESS = "0x" + "00" * 20

# Official Basenames deployments.
REGISTRIES = {
    8453: "0xb94704422c2a1e396835a571837aa5ae53285a95",
    84532: "0x1493b2567056c2181630115660963e13a8e32735",
}
L2_RESOLVERS = {
    8453: "0xc6d566a56a1aff6508b41f6c90ff131615583bcd",
    84532: "0x6533c94869d28faa8df77cc63f9e2b2d6cf77eba",
}


def namehash(name: str) -> bytes:
    """Return the ENS namehash of a dot-separated name."""
    if not isinstance(name, str):
        raise ValueError("name must be a string")
    normalized = name.strip().lower()
    if normalized == "":
        return b"\x00" * 32
    labels = normalized.split(".")
    if any(label == "" for label in labels):
        raise ValueError(f"name has an empty label: {name!r}")
    node = b"\x00" * 32
    for label in reversed(labels):
        node = keccak256(node + keccak256(label.encode("utf-8")))
    return node


def chain_coin_type(chain_id: int) -> str:
    """Return the reverse-record coin type label for a chain id."""
    if not isinstance(chain_id, int) or isinstance(chain_id, bool) or chain_id <= 0:
        raise ValueError("chain id must be a positive integer")
    if chain_id == 1:
        return "addr"
    return format((0x80000000 | chain_id) & 0xFFFFFFFF, "X")


def reverse_node(address: str, chain_id: int) -> bytes:
    """Return the Basename reverse node for an address on a Base chain."""
    normalized = normalize_address(address)
    address_node = keccak256(normalized[2:].encode("ascii"))
    parent = namehash(f"{chain_coin_type(chain_id)}.reverse")
    return keccak256(parent + address_node)


def _bytes32_call(selector: str, node: bytes) -> str:
    if len(node) != 32:
        raise ValueError("node must be 32 bytes")
    return "0x" + selector + node.hex()


def _decode_address_word(data: str) -> str:
    word = decode_uint256(data)
    return normalize_address("0x" + format(word, "040x")[-40:])


def _contracts(client: RpcClient) -> tuple[str, str]:
    chain_id = client.network.chain_id
    try:
        return REGISTRIES[chain_id], L2_RESOLVERS[chain_id]
    except KeyError as exc:
        raise ValueError(f"Basenames are not configured for chain id {chain_id}") from exc


@dataclass(frozen=True)
class BasenameResolution:
    name: str
    node: str
    resolver: str | None
    address: str | None


def resolve_basename(client: RpcClient, name: str) -> BasenameResolution:
    """Resolve a Basename to an address through the Base registry and resolver."""
    registry, _default_resolver = _contracts(client)
    node = namehash(name)
    resolver_raw = client.eth_call(registry, _bytes32_call(SELECTOR_RESOLVER, node))
    resolver = _decode_address_word(resolver_raw)
    normalized_name = name.strip().lower()
    if resolver == ZERO_ADDRESS:
        return BasenameResolution(
            name=normalized_name,
            node="0x" + node.hex(),
            resolver=None,
            address=None,
        )
    try:
        address_raw = client.eth_call(resolver, _bytes32_call(SELECTOR_ADDR, node))
        address = _decode_address_word(address_raw)
    except RpcError:
        address = None
    if address == ZERO_ADDRESS:
        address = None
    return BasenameResolution(
        name=normalized_name,
        node="0x" + node.hex(),
        resolver=resolver,
        address=address,
    )


def reverse_basename(client: RpcClient, address: str) -> str | None:
    """Return the primary Basename for an address, or None when unset."""
    _registry, resolver = _contracts(client)
    node = reverse_node(address, client.network.chain_id)
    raw = client.eth_call(resolver, _bytes32_call(SELECTOR_NAME, node))
    if raw in {"0x", "0x0", ""}:
        return None
    name = decode_string(raw).strip()
    return name or None
