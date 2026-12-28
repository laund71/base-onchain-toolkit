import json

from base_toolkit.balances import (
    get_allowance,
    get_decimals,
    get_erc20_balance,
    get_eth_balance,
    get_symbol,
    get_token_balance,
    get_total_supply,
    resolve_token,
)
from base_toolkit.rpc import RpcClient

OWNER = "0x5810557e386229a169c330e99a032952f468dc49"
SPENDER = "0x4200000000000000000000000000000000000010"
USDC = "0x833589fcd6edb6e08f4c7c32d4f71b54bda02913"


def word(value: int) -> str:
    return "0x" + format(value, "064x")


def dynamic_string(text: str) -> str:
    raw = text.encode()
    return "0x" + format(32, "064x") + format(len(raw), "064x") + raw.hex().ljust(64, "0")


class ScriptedTransport:
    def __init__(self, handler):
        self.handler = handler
        self.calls = []

    def __call__(self, url, payload, timeout):
        body = json.loads(payload.decode())
        self.calls.append(body)
        result = self.handler(body)
        return json.dumps({"jsonrpc": "2.0", "id": body["id"], "result": result}).encode()


def make_client(handler, network="base"):
    return RpcClient(network, rpc_urls=["https://rpc.example"], transport=ScriptedTransport(handler))


def test_resolve_known_symbols_and_addresses():
    client = make_client(lambda body: "0x0")
    assert resolve_token(client, "USDC") == USDC
    assert resolve_token(client, "WETH") == "0x4200000000000000000000000000000000000006"
    sepolia = make_client(lambda body: "0x0", network="base-sepolia")
    assert resolve_token(sepolia, "usdc") == "0x036cbd53842c5426634e7929541ec2318f3dcf7e"


def test_eth_balance():
    def handler(body):
        assert body["method"] == "eth_getBalance"
        assert body["params"][0] == OWNER
        return hex(2 * 10**18)

    client = make_client(handler)
    assert get_eth_balance(client, OWNER) == 2 * 10**18


def test_erc20_balance_and_allowance():
    def handler(body):
        assert body["method"] == "eth_call"
        call = body["params"][0]
        assert call["to"] == USDC
        if call["data"].startswith("0x70a08231"):
            return word(1_500_000)
        if call["data"].startswith("0xdd62ed3e"):
            return word(42)
        raise AssertionError(call["data"])

    client = make_client(handler)
    assert get_erc20_balance(client, "USDC", OWNER) == 1_500_000
    assert get_allowance(client, "USDC", OWNER, SPENDER) == 42


def test_token_metadata_and_formatted_balance():
    def handler(body):
        data = body["params"][0]["data"]
        if data.startswith("0x70a08231"):
            return word(2_500_000)
        if data.startswith("0x313ce567"):
            return word(6)
        if data.startswith("0x95d89b41"):
            return dynamic_string("USDC")
        if data.startswith("0x18160ddd"):
            return word(9_000_000)
        raise AssertionError(data)

    client = make_client(handler)
    details = get_token_balance(client, "USDC", OWNER)
    assert details.symbol == "USDC"
    assert details.decimals == 6
    assert details.raw == 2_500_000
    assert details.formatted == 2.5
    assert get_decimals(client, "USDC") == 6
    assert get_symbol(client, "USDC") == "USDC"
    assert get_total_supply(client, "USDC") == 9_000_000
