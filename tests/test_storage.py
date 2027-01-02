import json

import pytest

from base_toolkit.codec import encode
from base_toolkit.keccak import keccak256
from base_toolkit.rpc import RpcClient, RpcError
from base_toolkit.storage import (
    array_element_location,
    decode_storage_value,
    erc7201_slot,
    mapping_slot,
    read_storage_array,
    read_storage_bytes,
    storage_layout,
)

CONTRACT = "0x" + "11" * 20
ADDRESS = "0x" + "ab" * 20


def w(n):
    return n.to_bytes(32, "big")


def hx(n):
    return "0x" + w(n).hex()


def hashed(data):
    return int.from_bytes(keccak256(data), "big")


def make_client(storage):
    calls = []

    def transport(url, payload, timeout):
        req = json.loads(payload)
        calls.append(req)
        if req["method"] == "eth_blockNumber":
            result = "0x64"
        else:
            assert req["method"] == "eth_getStorageAt"
            assert req["params"][0].lower() == CONTRACT
            slot = int(req["params"][1], 16)
            result = "0x" + storage.get(slot % 2**256, bytes(32)).hex()
        return json.dumps({"jsonrpc": "2.0", "id": req["id"], "result": result}).encode()

    return RpcClient("base", rpc_urls=["https://example.invalid"], transport=transport), calls


def test_packed_layout():
    layout = storage_layout(["uint128", "uint64", "address", "bool", "string", "uint8"], 3)
    assert [(x.slot, x.offset) for x in layout] == [
        (hx(3), 0), (hx(3), 16), (hx(4), 0), (hx(4), 20), (hx(5), 0), (hx(6), 0)
    ]


def test_mapping_slots_and_nested_keys():
    outer = mapping_slot(2, "address", ADDRESS)
    assert outer == hx(hashed(encode(["address"], [ADDRESS]) + w(2)))
    inner = mapping_slot(outer, "string", "alice")
    assert inner == hx(hashed(b"alice" + bytes.fromhex(outer[2:])))
    assert mapping_slot(2, "bytes", b"alice") == hx(hashed(b"alice" + w(2)))
    assert mapping_slot(0, "bytes2", b"ab") == hx(hashed(b"ab" + bytes(30) + w(0)))
    with pytest.raises(ValueError):
        mapping_slot(0, "uint256[]", [])


def test_array_locations_and_non_dividing_widths():
    start = hashed(w(1))
    assert array_element_location(1, "uint24", 9).to_dict() == {"slot": hx(start), "offset": 27}
    assert array_element_location(1, "uint24", 10).to_dict() == {"slot": hx(start + 1), "offset": 0}
    assert array_element_location(5, "uint64", 5, fixed_size=8).to_dict() == {"slot": hx(6), "offset": 8}
    nested = array_element_location(5, "(uint128,uint128,address)", 2, fixed_size=3)
    assert nested.to_dict() == {"slot": hx(9), "offset": 0}
    assert storage_layout(["(uint8)[]"])[0].offset == 0
    with pytest.raises(ValueError):
        array_element_location(5, "uint64", 8, fixed_size=8)


def test_decode_packed_values():
    word = w(0x01 | (0xFE << 8) | (0x1234 << 16) | (int(ADDRESS[2:], 16) << 32))
    # The address occupies 20 bytes starting at byte 4.
    assert decode_storage_value(word, "bool", 0) is True
    assert decode_storage_value(word, "int8", 1) == -2
    assert decode_storage_value(word, "bytes2", 2) == b"\x12\x34"
    assert decode_storage_value(word, "address", 4).lower() == ADDRESS
    with pytest.raises(ValueError):
        decode_storage_value(w(2), "bool")
    with pytest.raises(ValueError):
        decode_storage_value(w(0), "uint128", 17)


def test_erc7201_known_openzeppelin_erc20_slot():
    assert erc7201_slot("openzeppelin.storage.ERC20") == (
        "0x52c63247e1f47db19d5ce0460030c497f067ca4cebf71ba98eeadabe20bace00"
    )


def test_read_array_pins_block_and_caches_words():
    start = hashed(w(4))
    client, calls = make_client({
        4: w(5),
        start: w(sum((i + 1) << (64 * i) for i in range(4))),
        start + 1: w(5),
    })
    assert read_storage_array(client, CONTRACT, 4, "uint64", start=1) == {
        "length": 5, "start": 1, "values": [2, 3, 4, 5], "block": "0x64"
    }
    assert len(calls) == 4
    assert all(call["params"][2] == "0x64" for call in calls if call["method"] == "eth_getStorageAt")
    assert read_storage_array(client, CONTRACT, 4, "uint64", start=9, block=100)["values"] == []


@pytest.mark.parametrize("length", [0, 1, 31, 32, 33, 64])
def test_read_short_and_long_bytes(length):
    data = bytes((i % 251) + 1 for i in range(length))
    storage = {}
    if length < 32:
        storage[7] = data + bytes(31 - length) + bytes([length * 2])
    else:
        storage[7] = w(length * 2 + 1)
        start = hashed(w(7))
        for i in range(0, length, 32):
            storage[start + i // 32] = data[i:i + 32].ljust(32, bytes(1))
    client, _ = make_client(storage)
    assert read_storage_bytes(client, CONTRACT, 7, block=1) == data


def test_invalid_storage_data_and_limits():
    client, _ = make_client({1: w(254), 2: w(1), 3: w(5000 * 2 + 1)})
    for slot in [1, 2, 3]:
        with pytest.raises(RpcError):
            read_storage_bytes(client, CONTRACT, slot)
    with pytest.raises(ValueError):
        read_storage_array(client, CONTRACT, 1, "uint8", limit=0)
    with pytest.raises(ValueError):
        mapping_slot(True, "uint8", 1)
