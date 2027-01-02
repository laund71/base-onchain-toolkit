"""Demonstrate attestation data, storage, Safe, Basename, and Aerodrome reads offline.

All RPC responses are simulated sample values. This example never contacts a
network and never signs or sends a transaction.

Usage:
    python examples/offline_contract_data.py
"""

from __future__ import annotations

import json

from base_toolkit.aerodrome import get_aerodrome_pool
from base_toolkit.basename_records import get_basename_records
from base_toolkit.codec import encode, function_selector
from base_toolkit.eas_data import decode_attestation_data, encode_attestation_data
from base_toolkit.rpc import RpcClient
from base_toolkit.safe import SENTINEL_MODULES, get_safe
from base_toolkit.storage import decode_storage_value, erc7201_slot, mapping_slot, storage_layout

SAFE = "0x" + "11" * 20
RESOLVER = "0x" + "22" * 20
FACTORY = "0x" + "33" * 20
POOL = "0x" + "44" * 20
TOKEN0 = "0x" + "aa" * 20
TOKEN1 = "0x" + "bb" * 20


def simulated_transport(url: str, payload: bytes, timeout: float) -> bytes:
    request = json.loads(payload)
    method = request["method"]
    if method == "eth_blockNumber":
        result = "0x10"
    elif method == "eth_getBalance":
        result = hex(10**18)
    elif method == "eth_call":
        responses = {
            "resolver(bytes32)": (["address"], [RESOLVER]),
            "text(bytes32,string)": (["string"], ["https://example.com"]),
            "contenthash(bytes32)": (["bytes"], [bytes.fromhex("e30101701220") + bytes([0x11]) * 32]),
            "getOwners()": (["address[]"], [[TOKEN0, TOKEN1]]),
            "getThreshold()": (["uint256"], [2]),
            "nonce()": (["uint256"], [4]),
            "VERSION()": (["string"], ["1.4.1"]),
            "getModulesPaginated(address,uint256)": (["address[]", "address"], [[], SENTINEL_MODULES]),
            "metadata()": (
                ["uint256", "uint256", "uint256", "uint256", "bool", "address", "address"],
                [10**18, 10**6, 10**21, 2_000 * 10**6, False, TOKEN0, TOKEN1],
            ),
            "factory()": (["address"], [FACTORY]),
            "getFee(address,bool)": (["uint256"], [30]),
            "getAmountOut(uint256,address)": (["uint256"], [1_992_000]),
        }
        selector = request["params"][0]["data"][:10]
        matches = [response for signature, response in responses.items() if function_selector(signature) == selector]
        if not matches:
            raise RuntimeError(f"unexpected simulated call {selector}")
        types, values = matches[0]
        result = "0x" + encode(types, values).hex()
    else:
        raise RuntimeError(f"unexpected simulated RPC method {method}")
    return json.dumps({"jsonrpc": "2.0", "id": request["id"], "result": result}).encode()


def main() -> int:
    client = RpcClient("base", rpc_urls=["https://example.invalid"], transport=simulated_transport)
    schema = "address recipient,uint256 score,string note"
    encoded = encode_attestation_data(schema, {"recipient": TOKEN0, "score": 95, "note": "sample"})
    layout = storage_layout(["uint128", "bool"])
    packed = (1234 | (1 << 128)).to_bytes(32, "big")
    output = {
        "simulated": True,
        "attestation": decode_attestation_data(schema, encoded),
        "storage": {
            "balance_slot": mapping_slot(0, "address", TOKEN0),
            "erc7201_slot": erc7201_slot("example.storage.Main"),
            "layout": [location.to_dict() for location in layout],
            "amount": decode_storage_value(packed, "uint128", layout[0].offset),
            "enabled": decode_storage_value(packed, "bool", layout[1].offset),
        },
        "basename": get_basename_records(client, "alice.base.eth", ["url"], content=True).to_dict(),
        "safe": get_safe(client, SAFE, owner=TOKEN0),
        "aerodrome": get_aerodrome_pool(client, POOL, token_in=TOKEN0, amount_in=10**18),
    }
    print(json.dumps(output, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
