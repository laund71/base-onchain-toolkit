"""Read-only contract code, proxy discovery, and deployment address derivation."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from base_toolkit.blocks import normalize_block_tag
from base_toolkit.checksum import to_checksum_address
from base_toolkit.codec import decode, encode, encode_call, hex_to_bytes
from base_toolkit.keccak import keccak256, keccak256_hex
from base_toolkit.rlp import encode_rlp
from base_toolkit.rpc import RpcClient, RpcError


def _address_bytes(address: str) -> bytes:
    encode(["address"], [address])
    return bytes.fromhex(address[2:])


def _eip1967(label: str) -> str:
    value = int.from_bytes(keccak256(label.encode("ascii")), "big") - 1
    return "0x" + format(value, "064x")


IMPLEMENTATION_SLOT = _eip1967("eip1967.proxy.implementation")
ADMIN_SLOT = _eip1967("eip1967.proxy.admin")
BEACON_SLOT = _eip1967("eip1967.proxy.beacon")


def create_address(sender: str, nonce: int) -> str:
    """Derive the checksummed address of a CREATE deployment."""
    if not isinstance(nonce, int) or isinstance(nonce, bool) or not 0 <= nonce < 2**64:
        raise ValueError("nonce must be an integer between 0 and 2**64 - 1")
    payload = encode_rlp([_address_bytes(sender), nonce])
    return to_checksum_address("0x" + keccak256(payload)[-20:].hex())


def create2_address(sender: str, salt: bytes | str, init_code: bytes | str) -> str:
    """Derive a CREATE2 address from the sender, 32-byte salt, and init code."""
    salt_bytes = hex_to_bytes(salt) if isinstance(salt, str) else salt
    code = hex_to_bytes(init_code) if isinstance(init_code, str) else init_code
    if not isinstance(salt_bytes, bytes) or len(salt_bytes) != 32:
        raise ValueError("CREATE2 salt must be 32 bytes")
    if not isinstance(code, bytes):
        raise ValueError("init code must be bytes or 0x-prefixed hex")
    payload = b"\xff" + _address_bytes(sender) + salt_bytes + keccak256(code)
    return to_checksum_address("0x" + keccak256(payload)[-20:].hex())


def _rpc_bytes(value: Any, label: str) -> bytes:
    try:
        return hex_to_bytes(value)
    except ValueError as exc:
        raise RpcError(f"{label} did not return valid hex data") from exc


def get_code(client: RpcClient, address: str, block: str | int = "latest") -> bytes:
    """Return deployed bytecode, or empty bytes when the account has no code."""
    target = "0x" + _address_bytes(address).hex()
    return _rpc_bytes(client.call("eth_getCode", [target, normalize_block_tag(block)]), "eth_getCode")


def get_storage(client: RpcClient, address: str, slot: int | str, block: str | int = "latest") -> bytes:
    """Read one 32-byte storage slot."""
    target = "0x" + _address_bytes(address).hex()
    if isinstance(slot, int) and not isinstance(slot, bool):
        if not 0 <= slot < 2**256:
            raise ValueError("storage slot must be between 0 and 2**256 - 1")
        key = "0x" + format(slot, "064x")
    elif isinstance(slot, str):
        raw = hex_to_bytes(slot)
        if len(raw) != 32:
            raise ValueError("hex storage slot must be 32 bytes")
        key = "0x" + raw.hex()
    else:
        raise ValueError("storage slot must be an integer or a 32-byte hex string")
    result = _rpc_bytes(client.call("eth_getStorageAt", [target, key, normalize_block_tag(block)]), "eth_getStorageAt")
    if len(result) != 32:
        raise RpcError("eth_getStorageAt did not return 32 bytes")
    return result


def _slot_address(value: bytes) -> str | None:
    if len(value) != 32:
        raise ValueError("proxy slot must be 32 bytes")
    if any(value[:12]):
        raise RpcError("proxy storage slot contains invalid address padding")
    if not any(value[12:]):
        return None
    return to_checksum_address("0x" + value[12:].hex())


@dataclass(frozen=True)
class ContractInfo:
    address: str
    code_size: int
    code_hash: str
    block: str
    proxy_type: str | None = None
    implementation: str | None = None
    admin: str | None = None
    beacon: str | None = None
    implementation_code_size: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def inspect_contract(client: RpcClient, address: str, block: str | int = "latest") -> ContractInfo:
    """Inspect bytecode and resolve one level of common proxy patterns.

    Recognizes EIP-1967 implementation and beacon proxies, EIP-1167 minimal
    proxies, and EIP-7702 delegation designators. All reads use the same block;
    a symbolic block tag is resolved to a block number first.
    """
    target = to_checksum_address("0x" + _address_bytes(address).hex())
    tag = normalize_block_tag(block)
    if not tag.startswith("0x"):
        if tag == "latest":
            tag = hex(client.block_number())
        else:
            raw = client.call("eth_getBlockByNumber", [tag, False])
            if not isinstance(raw, dict) or not isinstance(raw.get("number"), str):
                raise RpcError(f"block {tag} was not found")
            tag = normalize_block_tag(raw["number"])

    code = get_code(client, target, tag)
    proxy_type = None
    implementation = None
    admin = None
    beacon = None

    if (
        len(code) == 45
        and code[:10] == bytes.fromhex("363d3d373d3d3d363d73")
        and code[30:] == bytes.fromhex("5af43d82803e903d91602b57fd5bf3")
    ):
        proxy_type = "eip1167"
        implementation = to_checksum_address("0x" + code[10:30].hex())
    elif len(code) == 23 and code[:3] == bytes.fromhex("ef0100"):
        proxy_type = "eip7702"
        implementation = to_checksum_address("0x" + code[3:].hex())
    elif code:
        impl_word = get_storage(client, target, IMPLEMENTATION_SLOT, tag)
        admin_word = get_storage(client, target, ADMIN_SLOT, tag)
        beacon_word = get_storage(client, target, BEACON_SLOT, tag)
        implementation = _slot_address(impl_word)
        admin = _slot_address(admin_word)
        beacon = _slot_address(beacon_word)
        if implementation is not None and beacon is not None:
            raise RpcError("contract has both EIP-1967 implementation and beacon addresses")
        if implementation is not None:
            proxy_type = "eip1967"
        elif beacon is not None:
            proxy_type = "eip1967-beacon"
            result = client.eth_call(beacon, encode_call("implementation()"), tag)
            implementation = to_checksum_address(decode(["address"], result)[0])

    implementation_size = None
    if implementation is not None:
        implementation_size = len(get_code(client, implementation, tag))
    return ContractInfo(
        address=target,
        code_size=len(code),
        code_hash=keccak256_hex(code),
        block=tag,
        proxy_type=proxy_type,
        implementation=implementation,
        admin=admin,
        beacon=beacon,
        implementation_code_size=implementation_size,
    )
