"""Read-only ERC-721 helpers for Base NFT contracts."""

from __future__ import annotations

from base_toolkit.abi import (
    decode_string,
    decode_uint256,
    encode_balance_of,
    encode_uint256,
    normalize_address,
)
from base_toolkit.rpc import RpcClient, RpcError

SELECTOR_OWNER_OF = "6352211e"
SELECTOR_TOKEN_URI = "c87b56dd"
SELECTOR_NAME = "06fdde03"
SELECTOR_SYMBOL = "95d89b41"

ZERO_ADDRESS = "0x" + "00" * 20


def _token_id(token_id: int) -> int:
    if not isinstance(token_id, int) or isinstance(token_id, bool) or token_id < 0:
        raise ValueError("token id must be a non-negative integer")
    if token_id >= 2**256:
        raise ValueError("token id exceeds uint256")
    return token_id


def encode_owner_of(token_id: int) -> str:
    return "0x" + SELECTOR_OWNER_OF + encode_uint256(_token_id(token_id))


def encode_token_uri(token_id: int) -> str:
    return "0x" + SELECTOR_TOKEN_URI + encode_uint256(_token_id(token_id))


def encode_name() -> str:
    return "0x" + SELECTOR_NAME


def _contract(address: str) -> str:
    return normalize_address(address)


def get_nft_balance(client: RpcClient, contract: str, owner: str) -> int:
    """Return how many tokens of an ERC-721 contract an owner holds."""
    data = client.eth_call(_contract(contract), encode_balance_of(owner))
    return decode_uint256(data)


def get_nft_owner(client: RpcClient, contract: str, token_id: int) -> str | None:
    """Return the owner of a token id, or None when the token does not exist."""
    try:
        data = client.eth_call(_contract(contract), encode_owner_of(token_id))
    except RpcError:
        return None
    if data in {"0x", "0x0"}:
        return None
    owner = normalize_address("0x" + format(decode_uint256(data), "040x")[-40:])
    if owner == ZERO_ADDRESS:
        return None
    return owner


def get_token_uri(client: RpcClient, contract: str, token_id: int) -> str | None:
    """Return tokenURI for a token id, or None when the call reverts or is empty."""
    try:
        data = client.eth_call(_contract(contract), encode_token_uri(token_id))
    except RpcError:
        return None
    if data in {"0x", "0x0"}:
        return None
    uri = decode_string(data)
    return uri or None


def get_collection_name(client: RpcClient, contract: str) -> str:
    return decode_string(client.eth_call(_contract(contract), encode_name()))


def get_collection_symbol(client: RpcClient, contract: str) -> str:
    from base_toolkit.abi import encode_symbol

    return decode_string(client.eth_call(_contract(contract), encode_symbol()))
