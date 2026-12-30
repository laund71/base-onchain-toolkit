import pytest

from base_toolkit.siwe import (
    SiweError,
    is_base_chain,
    is_time_valid,
    parse_datetime,
    parse_siwe,
    require_base_chain,
)

ADDRESS = "0xC02aaA39b223FE8D0A0e5C4F27eAD9083C756Cc2"


def build(origin="example.com", statement=None, extra=(), chain="8453") -> str:
    lines = [
        f"{origin} wants you to sign in with your Ethereum account:",
        ADDRESS,
        "",
    ]
    if statement is not None:
        lines.append(statement)
    lines += [
        "",
        "URI: https://example.com/login",
        "Version: 1",
        f"Chain ID: {chain}",
        "Nonce: 32891756",
        "Issued At: 2021-09-30T16:25:24Z",
    ]
    lines.extend(extra)
    return "\n".join(lines)


def test_minimal_message() -> None:
    parsed = parse_siwe(build())
    assert parsed.domain == "example.com"
    assert parsed.address == ADDRESS
    assert parsed.scheme is None
    assert parsed.statement is None
    assert parsed.uri == "https://example.com/login"
    assert parsed.version == "1"
    assert parsed.chain_id == 8453
    assert parsed.nonce == "32891756"
    assert parsed.issued_at == "2021-09-30T16:25:24Z"
    assert parsed.expiration_time is None
    assert parsed.not_before is None
    assert parsed.request_id is None
    assert parsed.resources == ()


def test_all_optional_fields() -> None:
    parsed = parse_siwe(build(
        origin="https://example.com:3388",
        statement="I accept the terms: https://example.com/tos",
        extra=[
            "Expiration Time: 2021-10-01T00:00:00.123456789Z",
            "Not Before: 2021-09-30T10:25:24-06:00",
            "Request ID: some-request-123%20",
            "Resources:",
            "- ipfs://bafybeiemxf5abjwjbikoz4mc3a3dla6ual3jsgpdr4cjr3oz3evfyavhwq/",
            "- https://example.com/claim.json?x=1#part",
            "- urn:example:resource",
        ],
        chain="84532",
    ))
    assert parsed.scheme == "https"
    assert parsed.domain == "example.com:3388"
    assert parsed.statement == "I accept the terms: https://example.com/tos"
    assert parsed.expiration_time == "2021-10-01T00:00:00.123456789Z"
    assert parsed.not_before == "2021-09-30T10:25:24-06:00"
    assert parsed.request_id == "some-request-123%20"
    assert len(parsed.resources) == 3
    assert parsed.to_dict()["resources"] == list(parsed.resources)
    assert is_time_valid(parsed, parse_datetime("2021-09-30T17:00:00Z"))
    assert not is_time_valid(parsed, parse_datetime("2021-09-30T16:00:00Z"))
    assert not is_time_valid(parsed, parse_datetime("2021-10-02T00:00:00Z"))


@pytest.mark.parametrize(
    ("line", "field", "value"),
    [
        ("Expiration Time: 2022-01-01T00:00:00Z", "expiration_time", "2022-01-01T00:00:00Z"),
        ("Not Before: 2021-09-30T16:00:00Z", "not_before", "2021-09-30T16:00:00Z"),
        ("Request ID: abc", "request_id", "abc"),
        ("Request ID: ", "request_id", ""),
    ],
)
def test_single_optional_field(line: str, field: str, value: str) -> None:
    assert getattr(parse_siwe(build(extra=[line])), field) == value


@pytest.mark.parametrize("chain", ["8453", "84532"])
def test_base_chains(chain: str) -> None:
    parsed = parse_siwe(build(chain=chain))
    assert is_base_chain(parsed)
    assert require_base_chain(parsed) is parsed


def test_other_chain_parses_but_is_not_base() -> None:
    parsed = parse_siwe(build(chain="1"))
    assert not is_base_chain(parsed)
    assert not is_base_chain(True)
    with pytest.raises(SiweError, match="not Base"):
        require_base_chain(parsed)


@pytest.mark.parametrize("origin", ["localhost:3000", "[::1]:8080", "127.0.0.1"])
def test_local_domains(origin: str) -> None:
    assert parse_siwe(build(origin=origin)).domain == origin


def test_address_forms() -> None:
    assert parse_siwe(build().replace(ADDRESS, ADDRESS.lower())).address == ADDRESS.lower()


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("wants you to sign in", "wants you to login"),
        ("example.com wants", " wants"),
        ("example.com wants", "example.com/path wants"),
        ("example.com wants", "example.com:99999 wants"),
        (ADDRESS, "0x1234"),
        (ADDRESS, "0xc02aaA39b223FE8D0A0e5C4F27eAD9083C756Cc2"),
        ("URI: https://example.com/login\n", ""),
        ("URI: https://example.com/login", "URI: /relative"),
        ("URI: https://example.com/login", "URI: https:///missing"),
        ("URI: https://example.com/login", "URI: https://example.com/%zz"),
        ("Version: 1", "Version: 2"),
        ("Version: 1\n", ""),
        ("Chain ID: 8453", "Chain ID: -1"),
        ("Chain ID: 8453\n", ""),
        ("Nonce: 32891756", "Nonce: short"),
        ("Nonce: 32891756", "Nonce: invalid-nonce"),
        ("Nonce: 32891756\n", ""),
        ("Issued At: 2021-09-30T16:25:24Z", "Issued At: 2021-02-30T16:25:24Z"),
        ("Issued At: 2021-09-30T16:25:24Z", "Issued At: 2021-09-30T16:25:24"),
        ("Issued At: 2021-09-30T16:25:24Z", "Issued At: 2021-09-30T16:25:24+25:00"),
        ("Issued At: 2021-09-30T16:25:24Z", ""),
    ],
)
def test_malformed_required_fields(old: str, new: str) -> None:
    with pytest.raises(SiweError):
        parse_siwe(build().replace(old, new))


@pytest.mark.parametrize(
    "extra",
    [
        ["Unknown: value"],
        ["Nonce: 123456789"],
        ["Request ID: a", "Request ID: b"],
        ["Request ID: a", "Not Before: 2021-09-30T16:00:00Z"],
        ["Resources:", "https://example.com"],
        ["Resources:", "- not a uri"],
        ["Resources:", "- https://example.com", "Request ID: a"],
        ["Expiration Time: 2020-01-01T00:00:00Z"],
        [""],
    ],
)
def test_malformed_optional_fields(extra: list[str]) -> None:
    with pytest.raises(SiweError):
        parse_siwe(build(extra=extra))


def test_malformed_structure() -> None:
    for message in [
        "",
        build().replace("\n", "\r\n"),
        build().replace(ADDRESS + "\n\n", ADDRESS + "\n"),
        build(statement="invalid {statement}"),
        None,
    ]:
        with pytest.raises(SiweError):
            parse_siwe(message)  # type: ignore[arg-type]
