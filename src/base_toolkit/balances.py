"""Read ETH and ERC-20 balances and allowances on Base."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from base_toolkit.abi import (
    decode_string,
    decode_uint256,
    encode_allowance,
    encode_balance_of,
    encode_decimals,
    encode_symbol,
    encode_total_supply,
    normalize_address,
)
from base_toolkit.networks import Network
from base_toolkit.rpc import RpcClient


@dataclass(frozen=True)
class TokenBalance:
    token: str
    symbol: str
    decimals: int
    raw: int

    @property
    def formatted(self) -> Decimal:
        return Decimal(self.raw) / (Decimal(10) ** self.decimals)


def _client_network(client: RpcClient) -> Network:
    return client.network


def resolve_token(client: RpcClient, token: str) -> str:
    """Accept a token address or a known symbol such as USDC or WETH."""
    if token.startswith(("0x", "0X")):
        return normalize_address(token)
    return normalize_address(_client_network(client).token(token))


def get_eth_balance(client: RpcClient, address: str) -> int:
    """Return the native ETH balance in wei."""
    return client.get_balance(normalize_address(address))


def get_erc20_balance(client: RpcClient, token: str, owner: str) -> int:
    """Return the raw ERC-20 balance of owner."""
    token_address = resolve_token(client, token)
    data = client.eth_call(token_address, encode_balance_of(owner))
    return decode_uint256(data)


def get_allowance(client: RpcClient, token: str, owner: str, spender: str) -> int:
    """Return the raw ERC-20 allowance granted by owner to spender."""
    token_address = resolve_token(client, token)
    data = client.eth_call(token_address, encode_allowance(owner, spender))
    return decode_uint256(data)


def get_decimals(client: RpcClient, token: str) -> int:
    token_address = resolve_token(client, token)
    return decode_uint256(client.eth_call(token_address, encode_decimals()))


def get_symbol(client: RpcClient, token: str) -> str:
    token_address = resolve_token(client, token)
    return decode_string(client.eth_call(token_address, encode_symbol()))


def get_total_supply(client: RpcClient, token: str) -> int:
    token_address = resolve_token(client, token)
    return decode_uint256(client.eth_call(token_address, encode_total_supply()))


def get_token_balance(client: RpcClient, token: str, owner: str) -> TokenBalance:
    """Return raw and decimal-adjusted ERC-20 balance details."""
    token_address = resolve_token(client, token)
    raw = get_erc20_balance(client, token_address, owner)
    decimals = get_decimals(client, token_address)
    symbol = get_symbol(client, token_address)
    return TokenBalance(token=token_address, symbol=symbol, decimals=decimals, raw=raw)
