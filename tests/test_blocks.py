import json

import pytest

from base_toolkit.blocks import (
    get_block,
    get_receipt,
    get_transaction,
    normalize_block_tag,
    normalize_tx_hash,
)
from base_toolkit.rpc import RpcClient, RpcError

TX = "0x" + "ab" * 32
SENDER = "0x5810557e386229a169c330e99a032952f468dc49"
RECIPIENT = "0x4200000000000000000000000000000000000006"


class ScriptedTransport:
    def __init__(self, handler):
        self.handler = handler
        self.calls = []

    def __call__(self, url, payload, timeout):
        body = json.loads(payload.decode())
        self.calls.append(body)
        result = self.handler(body)
        return json.dumps({"jsonrpc": "2.0", "id": body["id"], "result": result}).encode()


def client_for(handler):
    transport = ScriptedTransport(handler)
    return RpcClient("base", rpc_urls=("https://example.invalid",), transport=transport), transport


def test_block_tag_normalization():
    assert normalize_block_tag("latest") == "latest"
    assert normalize_block_tag(16) == "0x10"
    assert normalize_block_tag("16") == "0x10"
    assert normalize_block_tag("0x0A") == "0xa"
    with pytest.raises(ValueError):
        normalize_block_tag("soon")
    with pytest.raises(ValueError):
        normalize_block_tag(-1)


def test_tx_hash_validation():
    assert normalize_tx_hash(TX.upper().replace("0X", "0x")) == TX
    with pytest.raises(ValueError):
        normalize_tx_hash("0x1234")
    with pytest.raises(ValueError):
        normalize_tx_hash("ab" * 32)


def test_get_block_summary():
    def handler(body):
        assert body["method"] == "eth_getBlockByNumber"
        assert body["params"] == ["0x10", False]
        return {
            "number": "0x10",
            "hash": "0x" + "11" * 32,
            "timestamp": "0x64",
            "gasUsed": "0x5208",
            "gasLimit": "0x1c9c380",
            "baseFeePerGas": "0x5",
            "transactions": ["0x" + "22" * 32, "0x" + "33" * 32],
        }

    client, _ = client_for(handler)
    block = get_block(client, 16)
    assert block.number == 16
    assert block.timestamp == 100
    assert block.base_fee_per_gas == 5
    assert block.transaction_count == 2


def test_missing_block_raises():
    client, _ = client_for(lambda body: None)
    with pytest.raises(RpcError, match="not found"):
        get_block(client, "latest")


def test_get_transaction_and_contract_creation():
    def handler(body):
        assert body["method"] == "eth_getTransactionByHash"
        assert body["params"] == [TX]
        return {
            "hash": TX,
            "blockNumber": None,
            "from": SENDER,
            "to": None,
            "value": "0x0",
            "nonce": "0x2",
            "gas": "0x5208",
            "input": "0x60016002",
        }

    client, _ = client_for(handler)
    tx = get_transaction(client, TX)
    assert tx.block_number is None
    assert tx.to_address is None
    assert tx.from_address == SENDER
    assert tx.nonce == 2
    assert tx.input_size == 4


def test_receipt_includes_l1_fee_and_status():
    def handler(body):
        assert body["method"] == "eth_getTransactionReceipt"
        return {
            "transactionHash": TX,
            "blockNumber": "0x10",
            "status": "0x1",
            "gasUsed": "0x5208",
            "effectiveGasPrice": "0x6",
            "l1Fee": "0x2a",
            "contractAddress": None,
            "logs": [{}, {}],
            "to": RECIPIENT,
        }

    client, _ = client_for(handler)
    receipt = get_receipt(client, TX)
    assert receipt.succeeded is True
    assert receipt.l1_fee == 42
    assert receipt.log_count == 2
    assert receipt.contract_address is None


def test_failed_receipt_status():
    def handler(body):
        return {
            "transactionHash": TX,
            "blockNumber": "0x1",
            "status": "0x0",
            "gasUsed": "0x1",
            "logs": [],
        }

    client, _ = client_for(handler)
    receipt = get_receipt(client, TX)
    assert receipt.succeeded is False
    assert receipt.l1_fee is None
