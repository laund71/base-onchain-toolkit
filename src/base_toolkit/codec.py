"""Generic, zero-dependency Solidity ABI codec.

Supports integers, addresses, booleans, bytes, strings, dynamic and fixed
arrays, and tuples. The existing ERC-20-specific helpers remain in abi.py.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Sequence

from base_toolkit.abi import encode_address
from base_toolkit.keccak import keccak256

_MAX_ITEMS = 100_000


@dataclass(frozen=True)
class _Type:
    kind: str
    size: int = 0
    elements: tuple["_Type", ...] = ()

    @property
    def dynamic(self) -> bool:
        if self.kind in {"bytes", "string", "array"}:
            return True
        if self.kind in {"fixed", "tuple"}:
            return any(element.dynamic for element in self.elements)
        return False

    @property
    def canonical(self) -> str:
        if self.kind in {"uint", "int", "fixedbytes"}:
            return f"{'bytes' if self.kind == 'fixedbytes' else self.kind}{self.size}"
        if self.kind == "array":
            return self.elements[0].canonical + "[]"
        if self.kind == "fixed":
            return self.elements[0].canonical + f"[{self.size}]"
        if self.kind == "tuple":
            return "(" + ",".join(element.canonical for element in self.elements) + ")"
        return self.kind


def hex_to_bytes(data: str) -> bytes:
    """Strictly decode an even-length, 0x-prefixed hex string."""
    if not isinstance(data, str) or not re.fullmatch(r"0[xX](?:[0-9a-fA-F]{2})*", data):
        raise ValueError("expected 0x-prefixed hex with an even number of digits")
    return bytes.fromhex(data[2:])


class _Parser:
    def __init__(self, text: str) -> None:
        if not isinstance(text, str):
            raise ValueError("ABI type must be a string")
        self.text = text
        self.pos = 0

    def peek(self) -> str:
        return self.text[self.pos : self.pos + 1]

    def consume(self, expected: str) -> None:
        if self.peek() != expected:
            raise ValueError(f"invalid ABI type {self.text!r}")
        self.pos += 1

    def parse(self, depth: int = 0) -> _Type:
        if depth > 32:
            raise ValueError("ABI type is nested too deeply")
        if self.peek() == "(":
            self.pos += 1
            result = _Type("tuple", elements=tuple(self.parse_list(depth + 1)))
            self.consume(")")
        else:
            match = re.compile(r"[a-z]+[0-9]*").match(self.text, self.pos)
            if match is None:
                raise ValueError(f"invalid ABI type {self.text!r}")
            token = match.group(0)
            self.pos = match.end()
            if token in {"address", "bool", "bytes", "string"}:
                result = _Type(token)
            elif token in {"uint", "int"}:
                result = _Type(token, 256)
            else:
                numeric = re.fullmatch(r"(uint|int|bytes)([1-9][0-9]*)", token)
                if numeric is None:
                    raise ValueError(f"unsupported ABI type {token!r}")
                kind, size = numeric.group(1), int(numeric.group(2))
                if kind == "bytes":
                    if size > 32:
                        raise ValueError("fixed bytes must be between bytes1 and bytes32")
                    kind = "fixedbytes"
                elif size > 256 or size % 8:
                    raise ValueError("integer size must be a multiple of 8 between 8 and 256")
                result = _Type(kind, size)
        suffix = re.compile(r"\[([0-9]*)\]")
        while self.peek() == "[":
            match = suffix.match(self.text, self.pos)
            if match is None:
                raise ValueError(f"invalid ABI type {self.text!r}")
            self.pos = match.end()
            length = match.group(1)
            if not length:
                result = _Type("array", elements=(result,))
            else:
                if length.startswith("0"):
                    raise ValueError("fixed array length must be positive")
                size = int(length)
                if size > _MAX_ITEMS:
                    raise ValueError("fixed array is too large")
                result = _Type("fixed", size, (result,))
        return result

    def parse_list(self, depth: int = 0) -> list[_Type]:
        if self.peek() == ")":
            return []
        items = [self.parse(depth)]
        while self.peek() == ",":
            self.pos += 1
            items.append(self.parse(depth))
        return items


def _type(text: str) -> _Type:
    parser = _Parser(text)
    result = parser.parse()
    if parser.pos != len(parser.text):
        raise ValueError(f"invalid ABI type {text!r}")
    return result


def canonical_type(text: str) -> str:
    """Validate a type and return its canonical Solidity representation."""
    return _type(text).canonical


def split_signature(signature: str) -> tuple[str, tuple[str, ...]]:
    """Parse a human-readable signature such as transfer(address to, uint256 amount)."""
    if not isinstance(signature, str):
        raise ValueError("signature must be a string")
    match = re.fullmatch(r"\s*([A-Za-z_$][A-Za-z0-9_$]*)\s*\((.*)\)\s*", signature, re.S)
    if match is None:
        raise ValueError(f"invalid signature {signature!r}")
    name, body = match.group(1), match.group(2).strip()
    params = _split_params(body)
    types = []
    for param in params:
        parts = param.split()
        if not parts:
            raise ValueError(f"invalid signature {signature!r}")
        types.append(canonical_type(_parameter_type(param)))
    return name, tuple(types)


def _parameter_type(param: str, depth: int = 0) -> str:
    """Extract a type from a parameter, removing optional names and modifiers."""
    if depth > 32:
        raise ValueError("ABI type is nested too deeply")
    text = param.strip()
    if text.startswith("("):
        nesting = 0
        end = -1
        for index, char in enumerate(text):
            if char == "(":
                nesting += 1
            elif char == ")":
                nesting -= 1
                if nesting == 0:
                    end = index
                    break
        if end < 0:
            raise ValueError(f"invalid signature parameter {param!r}")
        inner = _split_params(text[1:end])
        kind = "(" + ",".join(_parameter_type(item, depth + 1) for item in inner) + ")"
        rest = text[end + 1 :]
    else:
        parts = text.split(None, 1)
        if not parts:
            raise ValueError("empty signature parameter")
        kind = parts[0]
        rest = " " + parts[1] if len(parts) == 2 else ""
    suffix = re.match(r"(?:\[[0-9]*\])*", rest)
    assert suffix is not None
    kind += suffix.group(0)
    rest = rest[suffix.end() :]
    if rest and not rest[0].isspace():
        raise ValueError(f"invalid signature parameter {param!r}")
    if any(not re.fullmatch(r"[A-Za-z_$][A-Za-z0-9_$]*", part) for part in rest.split()):
        raise ValueError(f"invalid signature parameter {param!r}")
    return canonical_type(kind)


def _split_params(body: str) -> list[str]:
    if not body.strip():
        return []
    parts: list[str] = []
    depth = 0
    start = 0
    for index, char in enumerate(body):
        if char in "([":
            depth += 1
        elif char in ")]":
            depth -= 1
            if depth < 0:
                raise ValueError("unbalanced parentheses in signature")
        elif char == "," and depth == 0:
            parts.append(body[start:index].strip())
            start = index + 1
    if depth:
        raise ValueError("unbalanced parentheses in signature")
    parts.append(body[start:].strip())
    return parts


def _word(value: int) -> bytes:
    return value.to_bytes(32, "big")


def _pad(raw: bytes) -> bytes:
    return raw + b"\x00" * ((-len(raw)) % 32)


def _integer(value: Any, label: str) -> int:
    if not isinstance(value, int) or isinstance(value, bool):
        raise ValueError(f"{label} must be an integer")
    return value


def _sequence(value: Any, label: str) -> Sequence[Any]:
    if not isinstance(value, (list, tuple)):
        raise ValueError(f"{label} must be a list or tuple")
    return value


def _encode_tuple(types: Sequence[_Type], values: Sequence[Any]) -> bytes:
    _sequence(values, "ABI values")
    if len(types) != len(values):
        raise ValueError(f"expected {len(types)} ABI values, got {len(values)}")
    encoded = [_encode(kind, value) for kind, value in zip(types, values)]
    head_size = sum(32 if kind.dynamic else len(item) for kind, item in zip(types, encoded))
    head = bytearray()
    tail = bytearray()
    for kind, item in zip(types, encoded):
        if kind.dynamic:
            head += _word(head_size + len(tail))
            tail += item
        else:
            head += item
    return bytes(head + tail)


def _encode(kind: _Type, value: Any) -> bytes:
    name = kind.canonical
    if kind.kind == "uint":
        value = _integer(value, name)
        if not 0 <= value < 2**kind.size:
            raise ValueError(f"value out of range for {name}")
        return _word(value)
    if kind.kind == "int":
        value = _integer(value, name)
        limit = 2 ** (kind.size - 1)
        if not -limit <= value < limit:
            raise ValueError(f"value out of range for {name}")
        return value.to_bytes(32, "big", signed=True)
    if kind.kind == "bool":
        if not isinstance(value, bool):
            raise ValueError("bool value must be True or False")
        return _word(int(value))
    if kind.kind == "address":
        if not isinstance(value, str) or not re.fullmatch(r"0[xX][0-9a-fA-F]{40}", value):
            raise ValueError("address must be a 0x-prefixed 20-byte hex string")
        return bytes.fromhex(encode_address(value))
    if kind.kind == "fixedbytes":
        if not isinstance(value, (bytes, bytearray)) or len(value) != kind.size:
            raise ValueError(f"{name} must be exactly {kind.size} bytes")
        return bytes(value) + b"\x00" * (32 - kind.size)
    if kind.kind in {"bytes", "string"}:
        if kind.kind == "string":
            if not isinstance(value, str):
                raise ValueError("string value must be a str")
            raw = value.encode("utf-8")
        else:
            if not isinstance(value, (bytes, bytearray)):
                raise ValueError("bytes value must be bytes")
            raw = bytes(value)
        return _word(len(raw)) + _pad(raw)
    if kind.kind in {"array", "fixed"}:
        values = _sequence(value, name)
        if len(values) > _MAX_ITEMS:
            raise ValueError("ABI array is too large")
        if kind.kind == "fixed" and len(values) != kind.size:
            raise ValueError(f"{name} requires {kind.size} elements")
        body = _encode_tuple([kind.elements[0]] * len(values), values)
        return _word(len(values)) + body if kind.kind == "array" else body
    if kind.kind == "tuple":
        return _encode_tuple(kind.elements, _sequence(value, name))
    raise ValueError(f"unsupported ABI type {name}")


class _Budget:
    def __init__(self) -> None:
        self.remaining = 200_000

    def take(self, count: int = 1) -> None:
        self.remaining -= count
        if self.remaining < 0:
            raise ValueError("ABI data exceeds decoding limit")


def _slice(raw: bytes, offset: int, size: int) -> bytes:
    if offset < 0 or size < 0 or offset + size > len(raw):
        raise ValueError("ABI data is truncated or an offset is out of range")
    return raw[offset : offset + size]


def _static_size(kind: _Type) -> int:
    if kind.dynamic:
        return 32
    if kind.kind == "fixed":
        return kind.size * _static_size(kind.elements[0])
    if kind.kind == "tuple":
        return sum(_static_size(element) for element in kind.elements)
    return 32


def _decode(kind: _Type, raw: bytes, offset: int, budget: _Budget) -> Any:
    budget.take()
    name = kind.canonical
    if kind.kind == "tuple":
        return _decode_tuple(kind.elements, raw, offset, budget)
    if kind.kind in {"array", "fixed"}:
        if kind.kind == "array":
            count = int.from_bytes(_slice(raw, offset, 32), "big")
            offset += 32
        else:
            count = kind.size
        if count > _MAX_ITEMS:
            raise ValueError("ABI array is too large")
        element = kind.elements[0]
        if count * _static_size(element) > max(0, len(raw) - offset):
            raise ValueError("ABI array data is truncated")
        return list(_decode_tuple([element] * count, raw, offset, budget))

    word = _slice(raw, offset, 32)
    unsigned = int.from_bytes(word, "big")
    if kind.kind == "uint":
        if unsigned >= 2**kind.size:
            raise ValueError(f"decoded value out of range for {name}")
        return unsigned
    if kind.kind == "int":
        value = int.from_bytes(word, "big", signed=True)
        limit = 2 ** (kind.size - 1)
        if not -limit <= value < limit:
            raise ValueError(f"decoded value out of range for {name}")
        return value
    if kind.kind == "bool":
        if unsigned not in (0, 1):
            raise ValueError("invalid ABI boolean")
        return bool(unsigned)
    if kind.kind == "address":
        if unsigned >= 2**160:
            raise ValueError("invalid ABI address padding")
        return "0x" + word[12:].hex()
    if kind.kind == "fixedbytes":
        if any(word[kind.size :]):
            raise ValueError(f"invalid padding for {name}")
        return word[: kind.size]
    if kind.kind in {"bytes", "string"}:
        length = unsigned
        start = offset + 32
        body = _slice(raw, start, length)
        padding = _slice(raw, start + length, (-length) % 32)
        if any(padding):
            raise ValueError("invalid dynamic ABI padding")
        if kind.kind == "bytes":
            return body
        try:
            return body.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ValueError("ABI string is not valid UTF-8") from exc
    raise ValueError(f"unsupported ABI type {name}")


def _decode_tuple(types: Sequence[_Type], raw: bytes, base: int, budget: _Budget) -> tuple[Any, ...]:
    result = []
    cursor = base
    for kind in types:
        if kind.dynamic:
            relative = int.from_bytes(_slice(raw, cursor, 32), "big")
            target = base + relative
            if target >= len(raw):
                raise ValueError("ABI offset is out of range")
            result.append(_decode(kind, raw, target, budget))
        else:
            result.append(_decode(kind, raw, cursor, budget))
        cursor += _static_size(kind)
    return tuple(result)


def encode(types: Sequence[str], values: Sequence[Any]) -> bytes:
    """ABI-encode values according to a sequence of Solidity types."""
    return _encode_tuple([_type(text) for text in types], values)


def decode(types: Sequence[str], data: bytes | str) -> tuple[Any, ...]:
    """Decode ABI data. Nested arrays become lists and tuples remain tuples."""
    raw = data if isinstance(data, bytes) else hex_to_bytes(data)
    return _decode_tuple([_type(text) for text in types], raw, 0, _Budget())


def canonical_signature(signature: str) -> str:
    name, types = split_signature(signature)
    return f"{name}({','.join(types)})"


def function_selector(signature: str) -> str:
    """Return the four-byte function selector as 0x-prefixed hex."""
    return "0x" + keccak256(canonical_signature(signature).encode("utf-8"))[:4].hex()


def encode_call(signature: str, values: Sequence[Any] = ()) -> str:
    """Encode calldata locally. This function does not send a transaction."""
    _, types = split_signature(signature)
    return function_selector(signature) + encode(types, values).hex()


def decode_call(signature: str, data: str) -> tuple[Any, ...]:
    raw = hex_to_bytes(data)
    if len(raw) < 4:
        raise ValueError("calldata is shorter than a four-byte selector")
    if "0x" + raw[:4].hex() != function_selector(signature):
        raise ValueError("calldata selector does not match the function signature")
    _, types = split_signature(signature)
    return decode(types, raw[4:])


def decode_revert(data: str) -> dict[str, Any]:
    """Decode Solidity Error(string), Panic(uint256), or a custom error."""
    raw = hex_to_bytes(data)
    if not raw:
        return {"kind": "empty"}
    if len(raw) < 4:
        raise ValueError("revert data is shorter than a four-byte selector")
    selector = "0x" + raw[:4].hex()
    if selector == "0x08c379a0":
        return {"kind": "error", "message": decode(["string"], raw[4:])[0]}
    if selector == "0x4e487b71":
        return {"kind": "panic", "code": decode(["uint256"], raw[4:])[0]}
    return {"kind": "custom", "selector": selector, "data": "0x" + raw[4:].hex()}
