"""Lightweight JSON-RPC client with endpoint fallback and unit helpers.

Uses only the Python standard library. No wallet keys are read or stored.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from decimal import Decimal, InvalidOperation
from typing import Any, Callable, Sequence

from base_toolkit.networks import Network, get_network

WEI_PER_ETH = 10**18
WEI_PER_GWEI = 10**9

Transport = Callable[[str, bytes, float], bytes]


class RpcError(RuntimeError):
    """Raised when every configured RPC endpoint fails."""


def _default_transport(url: str, payload: bytes, timeout: float) -> bytes:
    request = urllib.request.Request(
        url,
        data=payload,
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def to_hex(value: int) -> str:
    """Encode a non-negative integer as a 0x-prefixed hex quantity."""
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise ValueError("hex quantities must be non-negative integers")
    return hex(value)


def from_hex(value: str | int) -> int:
    """Decode a 0x-prefixed hex quantity, or pass through an int."""
    if isinstance(value, bool):
        raise ValueError("booleans are not hex quantities")
    if isinstance(value, int):
        if value < 0:
            raise ValueError("hex quantities must be non-negative")
        return value
    if not isinstance(value, str) or not value.startswith(("0x", "0X")):
        raise ValueError(f"expected 0x-prefixed hex, got {value!r}")
    body = value[2:]
    if body == "":
        return 0
    try:
        return int(body, 16)
    except ValueError as exc:
        raise ValueError(f"invalid hex quantity {value!r}") from exc


def _decimal(value: str | int | Decimal) -> Decimal:
    if isinstance(value, bool):
        raise ValueError("booleans are not amounts")
    try:
        amount = Decimal(value)
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"invalid amount {value!r}") from exc
    if amount < 0:
        raise ValueError("amounts must be non-negative")
    return amount


def wei_to_eth(wei: int) -> Decimal:
    if not isinstance(wei, int) or isinstance(wei, bool) or wei < 0:
        raise ValueError("wei must be a non-negative integer")
    return Decimal(wei) / Decimal(WEI_PER_ETH)


def eth_to_wei(eth: str | int | Decimal) -> int:
    amount = _decimal(eth) * Decimal(WEI_PER_ETH)
    if amount != amount.to_integral_value():
        raise ValueError("ETH amount has more than 18 decimal places")
    return int(amount)


def wei_to_gwei(wei: int) -> Decimal:
    if not isinstance(wei, int) or isinstance(wei, bool) or wei < 0:
        raise ValueError("wei must be a non-negative integer")
    return Decimal(wei) / Decimal(WEI_PER_GWEI)


def gwei_to_wei(gwei: str | int | Decimal) -> int:
    amount = _decimal(gwei) * Decimal(WEI_PER_GWEI)
    if amount != amount.to_integral_value():
        raise ValueError("gwei amount has more than 9 decimal places")
    return int(amount)


class RpcClient:
    """JSON-RPC client that tries each endpoint until one succeeds."""

    def __init__(
        self,
        network: str | int | Network = "base",
        rpc_urls: Sequence[str] | None = None,
        timeout: float = 15.0,
        transport: Transport | None = None,
    ) -> None:
        self.network = network if isinstance(network, Network) else get_network(network)
        urls = tuple(rpc_urls) if rpc_urls is not None else self.network.rpc_urls
        if not urls:
            raise ValueError("at least one RPC URL is required")
        self.rpc_urls = urls
        self.timeout = timeout
        self.transport = transport or _default_transport
        self._next_id = 1

    def call(self, method: str, params: Sequence[Any] | None = None) -> Any:
        """Send one JSON-RPC request, falling back across endpoints."""
        request_id = self._next_id
        self._next_id += 1
        payload = json.dumps(
            {
                "jsonrpc": "2.0",
                "id": request_id,
                "method": method,
                "params": list(params or []),
            }
        ).encode("utf-8")

        errors: list[str] = []
        for url in self.rpc_urls:
            try:
                raw = self.transport(url, payload, self.timeout)
                body = json.loads(raw.decode("utf-8"))
            except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError, UnicodeDecodeError) as exc:
                errors.append(f"{url}: {exc}")
                continue

            if not isinstance(body, dict):
                errors.append(f"{url}: response was not a JSON object")
                continue
            if body.get("error"):
                # A JSON-RPC error is an application response, not an endpoint failure.
                error = body["error"]
                message = error.get("message", error) if isinstance(error, dict) else error
                raise RpcError(f"{method} failed: {message}")
            if "result" not in body:
                errors.append(f"{url}: missing result")
                continue
            return body["result"]

        raise RpcError(f"all RPC endpoints failed for {method}: " + "; ".join(errors))

    def chain_id(self) -> int:
        return from_hex(self.call("eth_chainId"))

    def block_number(self) -> int:
        return from_hex(self.call("eth_blockNumber"))

    def gas_price(self) -> int:
        return from_hex(self.call("eth_gasPrice"))

    def get_balance(self, address: str, block: str = "latest") -> int:
        return from_hex(self.call("eth_getBalance", [address, block]))

    def get_transaction_count(self, address: str, block: str = "latest") -> int:
        return from_hex(self.call("eth_getTransactionCount", [address, block]))

    def eth_call(self, to: str, data: str, block: str = "latest") -> str:
        result = self.call("eth_call", [{"to": to, "data": data}, block])
        if not isinstance(result, str):
            raise RpcError("eth_call did not return hex data")
        return result
