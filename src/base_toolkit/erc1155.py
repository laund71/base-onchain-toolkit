"""Read-only ERC-1155 multi-token and ERC-165 interface helpers."""

from __future__ import annotations

from typing import Any, Sequence

from base_toolkit.blocks import normalize_block_tag
from base_toolkit.codec import decode, encode, encode_call, hex_to_bytes
from base_toolkit.rpc import RpcClient, RpcError

ERC165_INTERFACE = bytes.fromhex("01ffc9a7")
ERC721_INTERFACE = bytes.fromhex("80ac58cd")
ERC1155_INTERFACE = bytes.fromhex("d9b67a26")
ERC1155_METADATA_INTERFACE = bytes.fromhex("0e89341c")


def _address(value: str) -> str:
    encode(["address"], [value])
    return "0x" + value[2:].lower()


def _read(client: RpcClient, contract: str, signature: str, args: Sequence[Any], outputs: Sequence[str], block: str) -> Any:
    target = _address(contract)
    data = encode_call(signature, args)
    raw = client.eth_call(target, data, normalize_block_tag(block))
    return decode(outputs, raw)[0]


def get_multi_token_balance(client: RpcClient, contract: str, owner: str, token_id: int, block: str = "latest") -> int:
    """Return the ERC-1155 balance of one token id."""
    return _read(client, contract, "balanceOf(address,uint256)", [owner, token_id], ["uint256"], block)


def get_multi_token_balances(
    client: RpcClient,
    contract: str,
    owner: str | Sequence[str],
    token_ids: Sequence[int],
    block: str = "latest",
) -> list[int]:
    """Read several ERC-1155 balances in one balanceOfBatch call.

    A single owner address applies to every token id. A sequence must contain
    exactly one owner per token id.
    """
    if isinstance(token_ids, (str, bytes)) or not isinstance(token_ids, Sequence):
        raise ValueError("token ids must be a sequence")
    ids = list(token_ids)
    if not ids:
        # Validate inputs even though no network request is needed.
        _address(contract)
        normalize_block_tag(block)
        if isinstance(owner, str):
            _address(owner)
        elif isinstance(owner, Sequence):
            if owner:
                raise ValueError("owners and token ids must have the same length")
        else:
            raise ValueError("owner must be an address or a sequence of addresses")
        return []
    if isinstance(owner, str):
        owners = [owner] * len(ids)
    elif isinstance(owner, Sequence):
        owners = list(owner)
    else:
        raise ValueError("owner must be an address or a sequence of addresses")
    if len(owners) != len(ids):
        raise ValueError("owners and token ids must have the same length")
    result = _read(
        client,
        contract,
        "balanceOfBatch(address[],uint256[])",
        [owners, ids],
        ["uint256[]"],
        block,
    )
    if len(result) != len(ids):
        raise RpcError("balanceOfBatch returned a different number of balances")
    return result


def is_approved_for_all(client: RpcClient, contract: str, owner: str, operator: str, block: str = "latest") -> bool:
    """Return whether an operator may manage all of the owner's tokens."""
    return _read(client, contract, "isApprovedForAll(address,address)", [owner, operator], ["bool"], block)


def expand_erc1155_uri(uri: str, token_id: int) -> str:
    """Substitute every ERC-1155 {id} placeholder with 64-digit lowercase hex."""
    encode(["uint256"], [token_id])
    if not isinstance(uri, str):
        raise ValueError("URI must be a string")
    return uri.replace("{id}", format(token_id, "064x"))


def get_multi_token_uri(client: RpcClient, contract: str, token_id: int, block: str = "latest") -> str:
    """Read and expand an ERC-1155 metadata URI."""
    uri = _read(client, contract, "uri(uint256)", [token_id], ["string"], block)
    return expand_erc1155_uri(uri, token_id)


def supports_interface(client: RpcClient, contract: str, interface_id: bytes | str, block: str = "latest") -> bool:
    """Query ERC-165 supportsInterface. Invalid interface id 0xffffffff returns False."""
    raw = hex_to_bytes(interface_id) if isinstance(interface_id, str) else interface_id
    if not isinstance(raw, bytes) or len(raw) != 4:
        raise ValueError("interface id must be four bytes")
    return _read(client, contract, "supportsInterface(bytes4)", [raw], ["bool"], block)
