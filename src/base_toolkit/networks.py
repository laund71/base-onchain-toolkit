"""Base Mainnet and Base Sepolia chain metadata and official addresses.

Predeploy addresses come from the Base contract address list:
https://docs.base.org/base-chain/network-information/base-contracts

USDC addresses are Circle's native USDC deployments on each network.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping


GAS_PRICE_ORACLE = "0x420000000000000000000000000000000000000F"
WETH = "0x4200000000000000000000000000000000000006"
L2_STANDARD_BRIDGE = "0x4200000000000000000000000000000000000010"
EAS = "0x4200000000000000000000000000000000000021"
SCHEMA_REGISTRY = "0x4200000000000000000000000000000000000020"

# Shared OP Stack predeploys. Same addresses on Base Mainnet and Base Sepolia.
_SHARED_PREDEPLOYS: dict[str, str] = {
    "GasPriceOracle": GAS_PRICE_ORACLE,
    "EAS": EAS,
    "SchemaRegistry": SCHEMA_REGISTRY,
    "L2StandardBridge": L2_STANDARD_BRIDGE,
    "WETH": WETH,
}


@dataclass(frozen=True)
class Network:
    """Static metadata for one Base network."""

    name: str
    chain_id: int
    rpc_urls: tuple[str, ...]
    explorer_url: str
    predeploys: Mapping[str, str]
    tokens: Mapping[str, str]

    def predeploy(self, name: str) -> str:
        try:
            return self.predeploys[name]
        except KeyError as exc:
            known = ", ".join(sorted(self.predeploys))
            raise KeyError(f"unknown predeploy {name!r}; known: {known}") from exc

    def token(self, symbol: str) -> str:
        key = symbol.upper()
        try:
            return self.tokens[key]
        except KeyError as exc:
            known = ", ".join(sorted(self.tokens))
            raise KeyError(f"unknown token {symbol!r}; known: {known}") from exc


BASE_MAINNET = Network(
    name="base",
    chain_id=8453,
    rpc_urls=(
        "https://mainnet.base.org",
        "https://base-rpc.publicnode.com",
    ),
    explorer_url="https://basescan.org",
    predeploys=dict(_SHARED_PREDEPLOYS),
    tokens={
        "USDC": "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913",
        "WETH": WETH,
    },
)

BASE_SEPOLIA = Network(
    name="base-sepolia",
    chain_id=84532,
    rpc_urls=(
        "https://sepolia.base.org",
        "https://base-sepolia-rpc.publicnode.com",
    ),
    explorer_url="https://sepolia.basescan.org",
    predeploys=dict(_SHARED_PREDEPLOYS),
    tokens={
        "USDC": "0x036CbD53842c5426634e7929541eC2318f3dCF7e",
        "WETH": WETH,
    },
)

NETWORKS: dict[str, Network] = {
    "base": BASE_MAINNET,
    "base-mainnet": BASE_MAINNET,
    "mainnet": BASE_MAINNET,
    "8453": BASE_MAINNET,
    "base-sepolia": BASE_SEPOLIA,
    "sepolia": BASE_SEPOLIA,
    "84532": BASE_SEPOLIA,
}


def get_network(name_or_chain_id: str | int) -> Network:
    """Look up a network by name or chain id."""
    key = str(name_or_chain_id).strip().lower()
    try:
        return NETWORKS[key]
    except KeyError as exc:
        raise KeyError(
            f"unknown network {name_or_chain_id!r}; use base (8453) or base-sepolia (84532)"
        ) from exc


def list_networks() -> tuple[Network, ...]:
    """Return the two supported networks, mainnet first."""
    return (BASE_MAINNET, BASE_SEPOLIA)
