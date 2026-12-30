"""Parse and validate EIP-4361 Sign-In with Ethereum messages offline.

This module does not verify signatures. Reference:
https://eips.ethereum.org/EIPS/eip-4361
"""

from __future__ import annotations

import ipaddress
import re
import string
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from base_toolkit.checksum import checksum_matches_or_unchecksummed

BASE_CHAIN_IDS = (8453, 84532)
_SUFFIX = " wants you to sign in with your Ethereum account:"
_UNRESERVED = string.ascii_letters + string.digits + "-._~"
_SUB_DELIMS = "!$&'()*+,;="
_RESERVED = ":/?#[]@" + _SUB_DELIMS
_PCHAR = _UNRESERVED + _SUB_DELIMS + ":@"
_URI_CHARS = set(_PCHAR + "/?#[]")
_DATETIME = re.compile(
    r"([0-9]{4})-([0-9]{2})-([0-9]{2})[Tt]"
    r"([0-9]{2}):([0-9]{2}):([0-9]{2})(?:\.([0-9]+))?"
    r"([Zz]|[+-][0-9]{2}:[0-9]{2})"
)
_SCHEME = re.compile(r"[A-Za-z][A-Za-z0-9+.\-]*")


class SiweError(ValueError):
    """Raised when a SIWE message is malformed."""


@dataclass(frozen=True)
class SiweMessage:
    """Parsed SIWE fields. Timestamps retain their original RFC 3339 text."""

    domain: str
    address: str
    uri: str
    version: str
    chain_id: int
    nonce: str
    issued_at: str
    scheme: str | None = None
    statement: str | None = None
    expiration_time: str | None = None
    not_before: str | None = None
    request_id: str | None = None
    resources: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        result = asdict(self)
        result["resources"] = list(self.resources)
        return result


def _chars(value: str, allowed: set[str], label: str, *, percent: bool = True) -> None:
    for char in value:
        if char not in allowed and not (percent and char == "%"):
            raise SiweError(f"invalid character in SIWE {label}")
    if percent and re.search(r"%(?![0-9A-Fa-f]{2})", value):
        raise SiweError(f"invalid percent encoding in SIWE {label}")


def _authority(value: str, label: str, *, allow_empty_host: bool = False) -> None:
    if value.count("@") > 1:
        raise SiweError(f"invalid SIWE {label}")
    host_port = value
    if "@" in value:
        userinfo, host_port = value.split("@", 1)
        _chars(userinfo, set(_UNRESERVED + _SUB_DELIMS + ":"), label)
    if host_port.startswith("["):
        end = host_port.find("]")
        if end < 0:
            raise SiweError(f"invalid IPv6 address in SIWE {label}")
        literal = host_port[1:end]
        try:
            ipaddress.IPv6Address(literal)
        except ValueError as exc:
            if not re.fullmatch(r"[vV][0-9A-Fa-f]+\.[" + re.escape(_UNRESERVED + _SUB_DELIMS) + r":]+", literal):
                raise SiweError(f"invalid IP literal in SIWE {label}") from exc
        remainder = host_port[end + 1 :]
        if remainder and not remainder.startswith(":"):
            raise SiweError(f"invalid SIWE {label}")
        port = remainder[1:] if remainder else ""
        host = literal
    else:
        host, separator, port = host_port.partition(":")
        _chars(host, set(_UNRESERVED + _SUB_DELIMS), label)
    if not host and not allow_empty_host:
        raise SiweError(f"SIWE {label} requires a host")
    if not re.fullmatch(r"[0-9]*", port) or (port and int(port) > 65535):
        raise SiweError(f"invalid port in SIWE {label}")


def _uri(value: str, label: str) -> str:
    _chars(value, _URI_CHARS, label)
    scheme, separator, rest = value.partition(":")
    if not separator or not _SCHEME.fullmatch(scheme):
        raise SiweError(f"SIWE {label} must be an absolute URI")
    if value.count("#") > 1:
        raise SiweError(f"invalid fragment in SIWE {label}")
    before_fragment = value.split("#", 1)[0]
    hier = before_fragment[len(scheme) + 1 :]
    path = hier.split("?", 1)[0]
    if path.startswith("//"):
        remainder = path[2:]
        authority = remainder.split("/", 1)[0]
        path = remainder[len(authority) :]
        _authority(authority, label, allow_empty_host=scheme.lower() not in {"http", "https"})
    if "[" in path or "]" in path:
        raise SiweError(f"invalid brackets in SIWE {label}")
    return value


def parse_datetime(value: str) -> datetime:
    """Parse an RFC 3339 timestamp into an aware datetime."""
    if not isinstance(value, str):
        raise SiweError("SIWE timestamp must be a string")
    match = _DATETIME.fullmatch(value)
    if match is None:
        raise SiweError(f"invalid RFC 3339 timestamp {value!r}")
    year, month, day, hour, minute, second = (int(match.group(i)) for i in range(1, 7))
    fraction = match.group(7) or ""
    zone = match.group(8)
    if zone in {"Z", "z"}:
        tz = timezone.utc
    else:
        offset_hours, offset_minutes = int(zone[1:3]), int(zone[4:6])
        if offset_hours > 23 or offset_minutes > 59:
            raise SiweError(f"invalid timestamp offset {value!r}")
        offset = timedelta(hours=offset_hours, minutes=offset_minutes)
        tz = timezone(-offset if zone[0] == "-" else offset)
    microsecond = int((fraction + "000000")[:6])
    try:
        return datetime(year, month, day, hour, minute, second, microsecond, tzinfo=tz)
    except ValueError as exc:
        raise SiweError(f"invalid RFC 3339 timestamp {value!r}") from exc


def parse_siwe(message: str) -> SiweMessage:
    """Parse an EIP-4361 message, raising SiweError for malformed input.

    Addresses may use a valid EIP-55 checksum or uniform letter case.
    The original message text is not normalized.
    """
    if not isinstance(message, str):
        raise SiweError("SIWE message must be a string")
    if "\r" in message:
        raise SiweError("SIWE messages must use LF line endings")
    lines = message.split("\n")
    if len(lines) < 9:
        raise SiweError("SIWE message is missing required lines")
    header = lines[0]
    if not header.endswith(_SUFFIX):
        raise SiweError("invalid SIWE header")
    origin = header[: -len(_SUFFIX)]
    scheme: str | None = None
    domain = origin
    if "://" in origin:
        scheme, domain = origin.split("://", 1)
        if not _SCHEME.fullmatch(scheme):
            raise SiweError("invalid SIWE scheme")
    _authority(domain, "domain")

    address = lines[1]
    if not re.fullmatch(r"0x[0-9a-fA-F]{40}", address) or not checksum_matches_or_unchecksummed(address):
        raise SiweError("invalid SIWE address or EIP-55 checksum")
    if lines[2] != "":
        raise SiweError("expected a blank line after the SIWE address")

    statement: str | None = None
    index = 3
    if lines[3] != "":
        statement = lines[3]
        _chars(statement, set(_RESERVED + _UNRESERVED + " "), "statement", percent=False)
        index = 4
    if lines[index] != "":
        raise SiweError("expected a blank line before the SIWE fields")
    index += 1

    def required(label: str) -> str:
        nonlocal index
        if index >= len(lines) or not lines[index].startswith(label + ": "):
            raise SiweError(f"expected SIWE field {label}")
        value = lines[index][len(label) + 2 :]
        index += 1
        if not value:
            raise SiweError(f"SIWE field {label} is empty")
        return value

    uri = _uri(required("URI"), "URI")
    version = required("Version")
    if version != "1":
        raise SiweError("unsupported SIWE version; expected 1")
    chain_text = required("Chain ID")
    if not re.fullmatch(r"[0-9]+", chain_text):
        raise SiweError("SIWE chain id must be a non-negative integer")
    try:
        chain_id = int(chain_text)
    except ValueError as exc:
        raise SiweError("SIWE chain id is too large") from exc
    nonce = required("Nonce")
    if not re.fullmatch(r"[A-Za-z0-9]{8,}", nonce):
        raise SiweError("SIWE nonce must contain at least 8 ASCII alphanumeric characters")
    issued_at = required("Issued At")
    issued = parse_datetime(issued_at)

    optional: dict[str, str] = {}
    resources: list[str] = []
    fields = [
        ("Expiration Time", "expiration_time"),
        ("Not Before", "not_before"),
        ("Request ID", "request_id"),
    ]
    position = 0
    while index < len(lines):
        line = lines[index]
        index += 1
        if line == "Resources:":
            for resource in lines[index:]:
                if not resource.startswith("- "):
                    raise SiweError("invalid SIWE resource line")
                resources.append(_uri(resource[2:], "resource"))
            break
        for candidate in range(position, len(fields)):
            label, key = fields[candidate]
            if line.startswith(label + ": "):
                value = line[len(label) + 2 :]
                if key == "request_id":
                    _chars(value, set(_PCHAR), "request id")
                else:
                    parse_datetime(value)
                optional[key] = value
                position = candidate + 1
                break
        else:
            raise SiweError(f"unexpected, duplicate, or out-of-order SIWE line: {line!r}")

    expiration = optional.get("expiration_time")
    if expiration is not None and parse_datetime(expiration) <= issued:
        raise SiweError("SIWE expiration time must be after the issued-at time")

    return SiweMessage(
        domain=domain,
        address=address,
        uri=uri,
        version=version,
        chain_id=chain_id,
        nonce=nonce,
        issued_at=issued_at,
        scheme=scheme,
        statement=statement,
        expiration_time=expiration,
        not_before=optional.get("not_before"),
        request_id=optional.get("request_id"),
        resources=tuple(resources),
    )


def is_base_chain(message: SiweMessage | int) -> bool:
    """Return whether the message or chain id refers to Base Mainnet or Base Sepolia."""
    chain_id = message.chain_id if isinstance(message, SiweMessage) else message
    return isinstance(chain_id, int) and not isinstance(chain_id, bool) and chain_id in BASE_CHAIN_IDS


def require_base_chain(message: SiweMessage) -> SiweMessage:
    """Return the message if it targets a Base network, otherwise raise SiweError."""
    if not is_base_chain(message):
        raise SiweError(f"SIWE chain id {message.chain_id} is not Base Mainnet (8453) or Base Sepolia (84532)")
    return message


def is_time_valid(message: SiweMessage, now: datetime | None = None) -> bool:
    """Check expiration and not-before constraints against the current or given time."""
    current = now if now is not None else datetime.now(timezone.utc)
    if current.tzinfo is None or current.utcoffset() is None:
        raise ValueError("now must be a timezone-aware datetime")
    if message.expiration_time is not None and current >= parse_datetime(message.expiration_time):
        return False
    if message.not_before is not None and current < parse_datetime(message.not_before):
        return False
    return True
