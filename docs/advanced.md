# Decoding, events, contracts, and fee history

These commands are read-only or run entirely offline. Network commands accept
--network base (the default) or --network base-sepolia.

## CLI

```bash
# Encode calldata offline. This does not create or send a transaction.
python -m base_toolkit abi-encode --signature 'transfer(address,uint256)' \
  --values '["0x1111111111111111111111111111111111111111", 1000000]'

# Decode either function calldata or raw ABI return data.
python -m base_toolkit abi-decode --signature 'transfer(address,uint256)' --data 0x...
python -m base_toolkit abi-decode --types '["uint256","string"]' --data 0x...
python -m base_toolkit decode-revert --data 0x...

# Decode serialized data offline.
python -m base_toolkit decode-rlp --data 0xc88363617483646f67
python -m base_toolkit decode-raw-tx --data 0x...

# Read ERC-1155 tokens.
python -m base_toolkit erc1155 --contract 0x... --owner 0x... --token-id 1 --token-id 2 --uri

# Read events. Repeat --address or --event to include more than one.
python -m base_toolkit logs --from-block 1000 --to-block 1010 --address 0x...
python -m base_toolkit receipt-logs --hash 0x...
python -m base_toolkit receipt-logs --hash 0x... \
  --event 'TipReceived(address indexed sender, uint256 amount, string note)'

# Inspect contracts and derive deployment addresses.
python -m base_toolkit contract --address 0x...
python -m base_toolkit create-address --sender 0x... --nonce 0
python -m base_toolkit create-address --sender 0x... --salt 0x... --init-code 0x...

# Check the chain and read fees.
python -m base_toolkit chain-check --client-version
python -m base_toolkit fee-history --count 5 --percentiles 10,50,90


# Convert token amounts offline.
python -m base_toolkit units --decimals 6 --amount 12.5 --symbol USDC
python -m base_toolkit units --decimals 18 --base-units 1000000000000000000

# Encode and decode Multicall3 data offline.
python -m base_toolkit multicall --encode '[{"target":"0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913","call_data":"0x313ce567","allow_failure":true}]'
python -m base_toolkit multicall --decode-call 0x...
python -m base_toolkit multicall --decode 0x...

# Hash typed data and parse sign-in messages offline.
python -m base_toolkit eip712-hash --file typed-data.json
python -m base_toolkit siwe-parse --file sign-in.txt --require-base

# Read token metadata and liquidity pair reserves.
python -m base_toolkit erc20-meta --contract 0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913 --block latest
python -m base_toolkit pair-reserves --pair 0x... --network base-sepolia --block latest

# Read ERC-4626 vaults, Chainlink feeds, and Base L1 origin data.
python -m base_toolkit vault --vault 0x... --block latest
python -m base_toolkit vault-quote --vault 0x... --assets 1000000
python -m base_toolkit vault-quote --vault 0x... --shares 1000000 --receiver 0x...
python -m base_toolkit price-feed --feed 0x... --now 1700000000 --max-age 3600
python -m base_toolkit l1-block --network base

# Verify Merkle proofs and hash ERC-2612 permits offline.
python -m base_toolkit merkle-verify --leaf 0x... --root 0x... --proof '[]'
python -m base_toolkit permit-hash --token-name 'USD Coin' --version 2 --chain-id 8453 --token 0x... --owner 0x... --spender 0x... --value 1000000 --nonce 0 --deadline 1800000000
python -m base_toolkit permit-nonce --token 0x... --owner 0x...

# Hash personal messages and read royalties, V3 pools, domains, signatures, and roles.
python -m base_toolkit personal-hash --message hello
python -m base_toolkit royalty --contract 0x... --token-id 1 --sale-price 10000 --check-interface
python -m base_toolkit v3-pool --pool 0x... --block latest
python -m base_toolkit eip712-domain --contract 0x...
python -m base_toolkit erc1271 --contract 0x... --hash 0x... --signature 0x...
python -m base_toolkit contract-owner --contract 0x...
python -m base_toolkit has-role --contract 0x... --role MINTER_ROLE --account 0x...

# Read Basename records, EAS data, storage, Safe wallets, and Aerodrome pools.
python -m base_toolkit basename-records --name alice.base.eth --key url --key avatar --evm-chain 8453 --content
python -m base_toolkit contenthash --data 0x...
python -m base_toolkit eas-encode --schema 'bool trusted' --values '{"trusted":true}'
python -m base_toolkit eas-decode --uid 0x...
python -m base_toolkit storage-slot --slot 0 --key-type address --key '"0x5810557e386229a169c330e99a032952f468dc49"'
python -m base_toolkit storage-read --contract 0x... --slot 0 --type uint256
python -m base_toolkit safe --safe 0x... --owner 0x...
python -m base_toolkit aerodrome-find --factory 0x... --token-a 0x... --token-b 0x... --stable
python -m base_toolkit aerodrome-pool --pool 0x... --token-in 0x... --amount-in 1000000 --slippage-bps 50
```

Replace each 0x... placeholder with the corresponding full value.

`eip712-hash` also accepts inline JSON with `--data`, and `siwe-parse` accepts
the message text with `--message`. Use `--file -` to read either input from
standard input. `multicall --encode` builds aggregate3 calldata,
`--decode-call` reverses that encoding, and `--decode` decodes the returned
results. All three Multicall3 CLI modes are offline.

## Library usage

### ABI encoding and decoding

`base_toolkit.codec` supports unsigned and signed integers, addresses, booleans,
fixed and dynamic bytes, strings, dynamic and fixed arrays, and tuples.
Signatures accept optional parameter names.

```python
from base_toolkit.codec import decode, decode_call, encode, encode_call

data = encode_call("tip(string)", ["hello"])
assert decode_call("tip(string note)", data) == ("hello",)
assert decode(["(uint8,int8)[]"], encode(["(uint8,int8)[]"], [[(1, -1)]])) == ([(1, -1)],)
```

`decode_revert` recognizes `Error(string)` and `Panic(uint256)` and returns the
selector and remaining data for custom errors. In CLI JSON input and output,
bytes are represented as `0x`-prefixed hex.

### ERC-1155 and ERC-165

```python
from base_toolkit.erc1155 import (
    ERC1155_INTERFACE, get_multi_token_balances, get_multi_token_uri, supports_interface,
)
from base_toolkit.rpc import RpcClient

client = RpcClient("base")
supports = supports_interface(client, contract, ERC1155_INTERFACE)
balances = get_multi_token_balances(client, contract, owner, [1, 2, 3])
uri = get_multi_token_uri(client, contract, 1)
```

URI substitution follows ERC-1155 and replaces `{id}` with a 64-character
lowercase hexadecimal token id. `is_approved_for_all` reads operator approvals.

### Event logs

```python
from base_toolkit.events import ERC20_TRANSFER, get_logs

logs = get_logs(
    client,
    from_block=1000,
    to_block=1050,
    address=client.network.token("USDC"),
    topics=[ERC20_TRANSFER.topic, None, ERC20_TRANSFER.topic_for("to", owner)],
    chunk_size=20,
)
```

Ranges include both endpoints. A query is limited to 100,000 blocks by default;
`max_blocks` changes that limit. Public RPC providers may impose smaller limits,
so reduce `chunk_size` if a provider rejects a query.

The default decoder distinguishes ERC-20 and ERC-721 transfers and approvals by
their layouts and also understands ERC-1155 transfers and `ApprovalForAll`.
Unknown or ambiguous logs retain their raw topics and data, with `event` set to
`None`. Indexed strings, bytes, arrays, and structs appear as hashes because the
original values are not stored in the log. The CLI omits unmatched logs when
`--event` is specified.

### Transactions and RLP

`base_toolkit.transactions.decode_raw_transaction` decodes legacy transactions,
EIP-2930 access-list transactions, EIP-1559 dynamic-fee transactions, EIP-4844
blob transactions in execution-layer form, and EIP-7702 set-code transactions.
It detects whether signature fields are present but does not verify the
signature or recover the sender. `base_toolkit.rlp` provides canonical encoding
and rejects malformed or non-canonical encodings.

### Contract inspection

`inspect_contract` returns bytecode size and hash and resolves one level of
EIP-1967 implementation or beacon proxies, EIP-1167 minimal proxies, and
EIP-7702 delegation designators. Custom proxy layouts are not resolved.
`get_code` and `get_storage` perform individual reads. `create_address` and
`create2_address` derive deployment addresses offline and do not deploy anything.

### Chain and fee history

`check_chain` raises `RpcError` if the endpoint reports a different chain id.
`get_fee_history` returns base fees, gas usage ratios, and priority fee
percentiles. Its `suggest_fees` method computes suggested EIP-1559 values from
twice the next base fee plus the median of the highest requested priority
percentile. These values are estimates only.

### Token units

`base_toolkit.units` converts token amounts with 0 through 77 decimals exactly,
using `Decimal`. It rejects negative amounts, booleans, floating-point input,
and amounts that require rounding. Formatting never uses scientific notation.

```python
from base_toolkit.units import format_units, from_base_units, to_base_units

base_units = to_base_units("12.5", 6)       # 12500000
amount = from_base_units(base_units, 6)     # Decimal("12.500000")
print(format_units(base_units, 6, "USDC"))  # 12.500000 USDC
```

### Multicall3

Multicall3 uses `0xcA11bde05977b3631167028862bE2a173976CA11` on both Base Mainnet
and Base Sepolia. `aggregate3` performs one read-only `eth_call`.

```python
from base_toolkit.codec import encode_call
from base_toolkit.multicall import Multicall3Call, encode_aggregate3
from base_toolkit.rpc import RpcClient

client = RpcClient("base")
calls = [
    Multicall3Call(client.network.token("USDC"), encode_call("decimals()"), allow_failure=True),
    Multicall3Call(client.network.token("USDC"), encode_call("symbol()")),
]
calldata = encode_aggregate3(calls)  # Offline encoding only.
```

Run the batch with `aggregate3(client, calls, block="latest")`. Each returned
`Multicall3Result` has `success` and `return_data`. A failed subcall with
`allow_failure=True` is returned with its revert data; if any required subcall
fails, Multicall3 reverts the whole batch. `decode_aggregate3` decodes return
data, and `decode_aggregate3_call` decodes calldata.

### EIP-712 typed data

```python
from base_toolkit.eip712 import domain_separator, hash_struct, hash_typed_data

types = {
    "Person": [
        {"name": "wallet", "type": "address"},
        {"name": "name", "type": "string"},
    ],
}
domain = {"name": "Base Toolkit", "version": "1", "chainId": 8453}
person = {"wallet": "0xC02aaA39b223FE8D0A0e5C4F27eAD9083C756Cc2", "name": "Alice"}
digest = hash_typed_data({
    "types": types,
    "primaryType": "Person",
    "domain": domain,
    "message": person,
})
separator = domain_separator(domain, types)
message_hash = hash_struct("Person", person, types)
```

The hasher supports nested structs, dynamic and fixed arrays, strings, bytes,
addresses, and integers. In JSON, represent bytes as `0x`-prefixed hex.
If `EIP712Domain` is omitted from `types`, its fields are inferred from the
domain object. The final digest is Keccak-256 of `0x1901`, the domain separator,
and the message hash. This module only hashes data; it does not sign it.

### Sign-In with Ethereum

Use `base_toolkit.siwe.parse_siwe(text)` to parse an EIP-4361 message into a
`SiweMessage`, which `to_dict()` converts into a dictionary. Invalid messages
raise `SiweError`, a subclass of `ValueError`. `is_base_chain` reports whether
the message targets Base Mainnet or Base Sepolia, and `require_base_chain`
raises an error for other chains. `is_time_valid` checks the optional expiration
and not-before timestamps. Parsing does not verify a signature; applications
must separately verify the signature, expected domain, and nonce.

### ERC-20 metadata and pair reserves

```python
from base_toolkit.defi import get_pair_reserves, get_token_metadata
from base_toolkit.rpc import RpcClient

client = RpcClient("base")
```

`get_token_metadata(client, token, block="latest")` returns the token's `name`,
`symbol`, `decimals`, and `total_supply`, plus a `formatted_total_supply`
property. It supports legacy bytes32 names and symbols.
`get_pair_reserves(client, pair, block="latest")` returns `token0`, `token1`,
`reserve0`, `reserve1`, and `block_timestamp_last`. Both readers raise
`RpcError` for reverted or invalid responses. Pass a fixed block number so all
reads refer to the same state.

### Examples

Run the offline examples from the repository root after installing the package:

```bash
python examples/offline_messages.py
python examples/offline_token_reads.py
```


### ERC-4626 vaults

`base_toolkit.vaults` reads `asset`, `totalAssets`, `totalSupply`, and share
`decimals`, and quotes `convertToShares`, `convertToAssets`,
`previewDeposit`, `previewRedeem`, and `maxDeposit`. The offline helpers
`preview_shares_offline` and `preview_assets_offline` apply the ERC-4626
virtual offset and round down. They do not model vault-specific fees.

### Chainlink price feeds

`base_toolkit.feeds.get_price_feed` reads `description`, `decimals`,
`version`, and `latestRoundData`. `formatted_answer` scales the signed
answer by the feed decimals. `is_stale` treats an incomplete round, a zero
update time, or an update older than the chosen maximum age as stale.

### Base L1Block

`base_toolkit.l1block.get_l1_block_attributes` reads the L1Block predeploy at
`0x4200000000000000000000000000000000000015`: L1 number, timestamp, base fee,
block hash, and sequence number. `blobBaseFee`, `baseFeeScalar`, and
`blobBaseFeeScalar` are included when present and otherwise reported as null.

### Merkle proofs

`base_toolkit.merkle` builds and verifies sorted-pair Merkle trees compatible
with OpenZeppelin `MerkleProof`. `merkle_root` promotes an odd node
unchanged. `verify_proof` returns whether a leaf and proof reconstruct the root.

### ERC-2612 permits

`base_toolkit.permit.build_permit_typed_data` builds Permit typed data and
`hash_permit` returns its EIP-712 digest. Neither function signs or submits a
permit. `get_permit_nonce` reads `nonces(owner)` and `DOMAIN_SEPARATOR()`
when the token exposes it.

### Protocol example

`python examples/offline_protocol_reads.py` prints offline vault share math, a
Merkle proof check, and a permit digest. It does not make a network call.

### EIP-191 personal messages

`base_toolkit.messages.personal_message_bytes` prefixes a message with
`\x19Ethereum Signed Message:\n` and the decimal byte length.
`hash_personal_message` returns the keccak256 digest of that payload.
String messages are encoded as UTF-8, so the length counts bytes rather than
characters. These helpers do not sign or recover a signature.

### ERC-2981 royalties

`base_toolkit.royalties.get_royalty_info` reads `royaltyInfo(tokenId, salePrice)`
and reports the receiver and royalty amount. `royalty_bps` is the royalty as
basis points of the sale price, rounded down, or null when the sale price is
zero. `supports_erc2981` reads `supportsInterface` for `0x2a55205a`.

### Uniswap V3 pools

`base_toolkit.pools.get_v3_pool_state` reads `token0`, `token1`, `fee`,
`tickSpacing`, `liquidity`, and `slot0`. The quoted price is the raw
token1/token0 ratio `(sqrtPriceX96 / 2**96) ** 2`. It is not adjusted for
token decimals.

### ERC-5267 domains

`base_toolkit.domains.get_eip712_domain` reads `eip712Domain()` and decodes
the fields bitmask: name `0x01`, version `0x02`, chain id `0x04`,
verifying contract `0x08`, and salt `0x10`.

### ERC-1271 contract signatures

`base_toolkit.erc1271.check_contract_signature` calls
`isValidSignature(bytes32, bytes)` with `eth_call`. The signature is valid
only when the returned magic value is `0x1626ba7e`.

### Ownable and AccessControl

`base_toolkit.access.get_owner` reads `owner()`. `has_role` reads
`hasRole(role, account)`, and `get_role_admin` reads `getRoleAdmin(role)`.
A role may be a name, which is hashed with keccak256, or a 32-byte id.

### Builder example

`python examples/offline_builder_reads.py` prints an EIP-191 personal-message
digest and the raw V3 price when `sqrtPriceX96` equals `2**96`. It does not
make a network call.

### Basename records

`base_toolkit.basename_records.get_basename_records` looks up the resolver in
the Basenames registry and reads only the requested records. Text keys are
case-sensitive. Unset records are returned as null. `evm_coin_type` converts an
EVM chain id into its ENSIP-11 coin type, using 60 for Ethereum. Other coin
types are returned as hexadecimal bytes. `decode_contenthash` decodes IPFS
and Swarm content hashes offline and retains the raw bytes of other protocols.
It does not download the referenced content.

### EAS attestation data

`base_toolkit.eas_data.encode_attestation_data` takes a schema such as
`address recipient,uint256 score,string note` and an object containing every
named field. Byte values in JSON are represented as 0x-prefixed hex strings.
`decode_attestation_data` rejects non-canonical ABI data.
`get_decoded_attestation` reads an attestation and its schema from Base.
Use `eas-decode --schema ... --data ...` to decode existing data offline.

### Solidity storage

`base_toolkit.storage.storage_layout` calculates locations for consecutive
state variables. `mapping_slot` derives a mapping entry, including string and
bytes keys, which are concatenated without padding. `array_element_location`
handles packed elements in dynamic and fixed-size arrays. `erc7201_slot`
derives a namespaced storage base. Offsets count bytes from the least
significant byte of the storage word.

`read_storage_array` reads a bounded slice of an elementary array, and
`read_storage_bytes` reads short or long bytes and strings. Both pin their
reads to one block. Supply decimal slot numbers or full 32-byte hex slots to
the CLI. Mapping keys passed to `storage-slot --key` must be JSON values.

```python
from base_toolkit.storage import decode_storage_value, mapping_slot, storage_layout

layout = storage_layout(["uint128", "bool"])
balances = mapping_slot(2, "address", "0x5810557e386229a169c330e99a032952f468dc49")
packed = (12 | (1 << 128)).to_bytes(32, "big")
assert decode_storage_value(packed, "bool", layout[1].offset) is True
```

### Safe multisig

`base_toolkit.safe.get_safe` reads owners, the signing threshold, nonce,
version, native balance, and all enabled modules at one block. Pass `owner`
to also check ownership. Safe versions before paginated module support do not
implement `getModulesPaginated`, and the snapshot reports an error for those
contracts. An uninitialized Safe is reported with `initialized` set to false.

### Aerodrome v2 pools

`base_toolkit.aerodrome.find_aerodrome_pool` queries an Aerodrome v2 factory
for the stable or volatile pool of two tokens. `get_aerodrome_pool` reads
pool metadata and the factory fee. `decimal_scale0` and `decimal_scale1` are
the scaling factors `10 ** decimals` returned by the pool. Supplying
`token_in` and `amount_in` adds a read-only `getAmountOut` quote and a
minimum output using the requested slippage. The default slippage is 50 basis
points. This module reads Aerodrome v2 pools, not Aerodrome Slipstream pools.

### Contract data example

`python examples/offline_contract_data.py` demonstrates all five modules with
a simulated RPC transport. It does not make a network call.
