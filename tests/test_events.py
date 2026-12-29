import json

import pytest

from base_toolkit.codec import encode
from base_toolkit.events import (
    ERC20_TRANSFER,
    ERC1155_TRANSFER_BATCH,
    ERC721_TRANSFER,
    EventDefinition,
    get_logs,
    get_receipt_logs,
    parse_log,
)
from base_toolkit.keccak import keccak256_hex
from base_toolkit.rpc import RpcClient, RpcError

A = "0x" + "11" * 20
B = "0x" + "22" * 20
C = "0x" + "33" * 20
TX = "0x" + "ab" * 32


def word(value):
    return "0x" + value.to_bytes(32, "big").hex()


def transfer(nft=False):
    if nft:
        topics = [ERC721_TRANSFER.topic, ERC721_TRANSFER.topic_for("from", A), ERC721_TRANSFER.topic_for("to", B), word(5)]
        data = "0x"
    else:
        topics = [ERC20_TRANSFER.topic, ERC20_TRANSFER.topic_for("from", A), ERC20_TRANSFER.topic_for("to", B)]
        data = word(5)
    return {"address": C, "topics": topics, "data": data, "blockNumber": "0xa", "transactionHash": TX, "logIndex": "0x0"}


def test_distinguishes_erc20_and_erc721_transfers():
    assert ERC20_TRANSFER.topic == "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"
    assert parse_log(transfer()).args == {"from": A, "to": B, "value": 5}
    assert parse_log(transfer(True)).args == {"from": A, "to": B, "tokenId": 5}


def test_batch_custom_anonymous_and_unknown_events():
    batch = {"address": C, "topics": [
        ERC1155_TRANSFER_BATCH.topic,
        ERC1155_TRANSFER_BATCH.topic_for("operator", A),
        ERC1155_TRANSFER_BATCH.topic_for("from", A),
        ERC1155_TRANSFER_BATCH.topic_for("to", B),
    ], "data": "0x" + encode(["uint256[]", "uint256[]"], [[1, 2], [3, 4]]).hex()}
    assert parse_log(batch).args["ids"] == [1, 2]

    custom = EventDefinition("event TipReceived(address indexed sender, uint256 amount, string note)")
    log = {"address": C, "topics": [custom.topic, custom.topic_for("sender", A)],
           "data": "0x" + encode(["uint256", "string"], [9, "thanks"]).hex()}
    assert parse_log(log).event is None
    assert parse_log(log, [custom]).args == {"sender": A, "amount": 9, "note": "thanks"}

    anonymous = EventDefinition("Secret((uint8 x, uint8 y) indexed pair, uint8 value) anonymous")
    topic = keccak256_hex(encode(["uint8", "uint8"], [1, 2]))
    assert anonymous.topic_for("pair", (1, 2)) == topic
    assert anonymous.decode([topic], word(3)) == {"pair": topic, "value": 3}

    labels = EventDefinition("Label(string indexed label)")
    assert labels.topic_for("label", "base") == keccak256_hex(b"base")
    nested = EventDefinition("Nested(string[] indexed labels)")
    assert nested.topic_for("labels", ["a"]) == keccak256_hex(b"a" + b"\x00" * 31)


def make_client(receipt=False):
    calls = []

    def transport(url, payload, timeout):
        request = json.loads(payload)
        calls.append(request)
        method = request["method"]
        if method == "eth_blockNumber":
            result = hex(10)
        elif method == "eth_getLogs":
            result = [transfer()] if int(request["params"][0]["fromBlock"], 16) == 8 else []
        elif method == "eth_getTransactionReceipt":
            result = {"logs": [transfer(True)]} if receipt else None
        else:
            raise AssertionError(method)
        return json.dumps({"jsonrpc": "2.0", "id": request["id"], "result": result}).encode()

    return RpcClient(transport=transport), calls


def test_chunked_logs_and_filters():
    client, calls = make_client()
    logs = get_logs(client, 3, "latest", address=[C], topics=[ERC20_TRANSFER.topic, None], chunk_size=4)
    queries = [call["params"][0] for call in calls if call["method"] == "eth_getLogs"]
    assert [(int(q["fromBlock"], 16), int(q["toBlock"], 16)) for q in queries] == [(3, 6), (7, 10)]
    assert queries[0]["address"] == [C]
    assert queries[0]["topics"] == [ERC20_TRANSFER.topic, None]
    assert logs == []

    client, calls = make_client()
    logs = get_logs(client, 8, 10, chunk_size=2)
    assert len(logs) == 1
    assert [(q["params"][0]["fromBlock"], q["params"][0]["toBlock"]) for q in calls] == [("0x8", "0x9"), ("0xa", "0xa")]


def test_invalid_ranges_do_not_query_logs():
    client, calls = make_client()
    with pytest.raises(ValueError):
        get_logs(client, 5, 4)
    with pytest.raises(ValueError):
        get_logs(client, 1, 10, max_blocks=5)
    with pytest.raises(ValueError):
        get_logs(client, 1, 2, chunk_size=0)
    with pytest.raises(ValueError):
        get_logs(client, 1, 2, topics=["0x12"])
    assert calls == []


def test_receipt_logs():
    client, _ = make_client(receipt=True)
    assert get_receipt_logs(client, TX)[0].args["tokenId"] == 5
    missing, _ = make_client()
    with pytest.raises(RpcError):
        get_receipt_logs(missing, TX)


def test_invalid_events_and_logs():
    with pytest.raises(ValueError):
        EventDefinition("Bad(uint8 indexed a,uint8 indexed b,uint8 indexed c,uint8 indexed d)")
    with pytest.raises(ValueError):
        ERC20_TRANSFER.topic_for("value", 1)
    with pytest.raises(ValueError):
        ERC20_TRANSFER.decode([ERC20_TRANSFER.topic], "0x")
    with pytest.raises(RpcError):
        parse_log({"address": C, "topics": ["0x01"], "data": "0x"})
    malformed = transfer()
    malformed["data"] = "0x01"
    assert parse_log(malformed).event is None
