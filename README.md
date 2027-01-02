# base-onchain-toolkit

Zero-dependency Python 3 and Solidity starter toolkit for builders on **Base Mainnet** (`8453`) and **Base Sepolia** (`84532`).

The Python package uses only the standard library. It talks to public JSON-RPC endpoints, encodes a small set of ERC-20 calls, reads ETH and token balances, estimates Base fees, and checks published Base Guild Onchain thresholds. It also checksums addresses, reads blocks and receipts, resolves Basenames, looks up EAS attestations, and reads ERC-721 ownership. It also supports generic ABI encoding, ERC-1155, event logs, offline transaction decoding, proxy inspection, and fee history. A minimal tip-jar contract lives in `contracts/`.

## Requirements

- Python 3.10 or newer
- No third-party runtime dependencies

## Install for development

```bash
git clone https://github.com/laund71/base-onchain-toolkit.git
cd base-onchain-toolkit
python -m pip install -e .
python -m pytest
```

## CLI

```bash
python -m base_toolkit networks
python -m base_toolkit gas --network base --gas-limit 21000 --tx-size 110
python -m base_toolkit gas --network base-sepolia --gas-limit 21000
python -m base_toolkit guild-check --tx-count 50 --days-since-last-tx 4 --holdings-usd 150
python -m base_toolkit guild-check --address 0x5810557e386229a169c330e99a032952f468dc49 --days-since-last-tx 4 --eth-price-usd 2000
python -m base_toolkit checksum --address 0x5810557e386229a169c330e99a032952f468dc49
python -m base_toolkit block --network base --block latest
python -m base_toolkit tx --hash 0x...
python -m base_toolkit receipt --hash 0x...
python -m base_toolkit basename --name alice.base.eth
python -m base_toolkit basename --address 0x5810557e386229a169c330e99a032952f468dc49
python -m base_toolkit attestation --uid 0x...
python -m base_toolkit attestation --uid 0x... --schema
python -m base_toolkit nft --contract 0x... --owner 0x5810557e386229a169c330e99a032952f468dc49
python -m base_toolkit nft --contract 0x... --token-id 1
```

`networks` prints chain ids, public RPC URLs, official predeploys, and USDC/WETH addresses.

`gas` estimates the L2 execution fee from `eth_gasPrice` and the L1 data fee from the GasPriceOracle predeploy (`getL1FeeUpperBound`). It also reads the operator fee when that method is available.

`guild-check` is read-only. It compares a transaction count, days since the last transaction, and USD holdings with the Base Guild Onchain thresholds: Active on Base (a transaction within 30 days), transaction tiers 10 / 50 / 100 / 1,000, and holding tiers $1+ / $100+ / $1,000+. An outgoing nonce is a lower bound, not a Guild verdict.

`checksum` prints the EIP-55 mixed-case form of an address. It does not call the network.

`block`, `tx`, and `receipt` read block headers, transactions, and receipts. Receipts include the Base `l1Fee` field when the node returns it.

`basename` resolves a name through the official Basenames registry and resolver, or reverse-resolves an address through the L2 resolver. Reverse lookup uses the ENSIP-11 coin type for the selected Base chain.

`attestation` reads an EAS attestation from the EAS predeploy, or a schema from the schema registry when `--schema` is set. A zero uid is reported as no result.

`nft` reads an ERC-721 collection name and, when requested, `balanceOf`, `ownerOf`, and `tokenURI`. A reverted `ownerOf` or `tokenURI` is reported as null.

See [docs/advanced.md](docs/advanced.md) for ABI decoding, ERC-1155, event logs, raw transactions, contract inspection, fee history, token units, Multicall3, EIP-712, Sign-In with Ethereum, ERC-4626, Chainlink, L1Block, Merkle proof, ERC-2612, EIP-191, ERC-2981, Uniswap V3, ERC-5267, ERC-1271, access-control, Basename records, EAS data, Solidity storage, Safe, and Aerodrome commands.

## Library layout

| Module | Purpose |
| --- | --- |
| `base_toolkit.networks` | Base Mainnet and Base Sepolia metadata and addresses |
| `base_toolkit.rpc` | JSON-RPC client with endpoint fallback, plus wei/gwei helpers |
| `base_toolkit.abi` | ABI helpers for `balanceOf`, `allowance`, `decimals`, `symbol`, and `totalSupply` |
| `base_toolkit.balances` | ETH and ERC-20 balance and allowance reads |
| `base_toolkit.gas` | L2 execution, L1 data, and operator fee estimates |
| `base_toolkit.guild` | Read-only Base Guild Onchain threshold checks |
| `base_toolkit.keccak` | Pure-Python Keccak-256 |
| `base_toolkit.checksum` | EIP-55 checksum addresses |
| `base_toolkit.blocks` | Block, transaction, and receipt summaries |
| `base_toolkit.basenames` | Read-only Basename forward and reverse resolution |
| `base_toolkit.eas` | Read-only EAS attestation and schema lookups |
| `base_toolkit.nfts` | Read-only ERC-721 balance, owner, and token URI helpers |
| `base_toolkit.codec` | Generic Solidity ABI encoding, decoding, and revert decoding |
| `base_toolkit.erc1155` | Read-only ERC-1155 and ERC-165 reads |
| `base_toolkit.events` | Chunked event log queries and event decoding |
| `base_toolkit.rlp` | Canonical RLP encoding and decoding |
| `base_toolkit.transactions` | Offline decoding of serialized transactions |
| `base_toolkit.contracts` | Contract bytecode, proxy discovery, and CREATE/CREATE2 addresses |
| `base_toolkit.fee_history` | Chain id verification and EIP-1559 fee history |
| `base_toolkit.units` | Exact conversions between integer base units and decimal token amounts |
| `base_toolkit.multicall` | Multicall3 aggregate3 encoding, decoding, and read-only batched calls |
| `base_toolkit.eip712` | Offline EIP-712 typed structured data hashing |
| `base_toolkit.siwe` | Offline EIP-4361 Sign-In with Ethereum message parsing |
| `base_toolkit.defi` | Read-only ERC-20 metadata and Uniswap V2-style pair reserves |
| `base_toolkit.vaults` | Read-only ERC-4626 vault state and share conversion quotes |
| `base_toolkit.feeds` | Read-only Chainlink aggregator rounds and staleness checks |
| `base_toolkit.l1block` | Read-only Base L1Block predeploy attributes |
| `base_toolkit.merkle` | Offline sorted-pair Merkle roots and proof verification |
| `base_toolkit.permit` | Offline ERC-2612 permit hashing and read-only nonce lookups |
| `base_toolkit.access` | Read-only Ownable owner and AccessControl role checks |
| `base_toolkit.messages` | Offline EIP-191 personal signed message hashing |
| `base_toolkit.royalties` | Read-only ERC-2981 royalty info lookups |
| `base_toolkit.pools` | Read-only Uniswap V3 pool state and raw price math |
| `base_toolkit.domains` | Read-only ERC-5267 EIP-712 domain lookups |
| `base_toolkit.erc1271` | Read-only ERC-1271 contract signature checks |
| `base_toolkit.basename_records` | Read-only Basename text records, content hashes, and multi-coin addresses |
| `base_toolkit.eas_data` | Named EAS attestation data encoding and decoding |
| `base_toolkit.storage` | Solidity storage slot derivation and packed storage reads |
| `base_toolkit.safe` | Read-only Safe multisig configuration and enabled modules |
| `base_toolkit.aerodrome` | Read-only Aerodrome v2 stable and volatile pools and quotes |
| `contracts/BaseTipJar.sol` | Minimal owner-withdraw tip jar |

## Examples

See [examples/README.md](examples/README.md) for small read-only scripts.

## Contracts

See [contracts/README.md](contracts/README.md) for `BaseTipJar` behavior and ABI notes.

## License

MIT. See [LICENSE](LICENSE).
