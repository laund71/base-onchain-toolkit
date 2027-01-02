# Examples

These scripts are read-only. They run offline or use public Base RPC endpoints and never load a private key.

Run them from the repository root after installing the package:

```bash
python -m pip install -e .
python examples/checksum_address.py 0x5810557e386229a169c330e99a032952f468dc49
python examples/read_block.py
python examples/decode_calldata.py
python examples/read_transfers.py WETH --network base --blocks 2
python examples/offline_messages.py
python examples/offline_token_reads.py
python examples/offline_protocol_reads.py
python examples/offline_contract_data.py
```

`checksum_address.py` does not make a network call. `read_block.py` calls `eth_getBlockByNumber` on Base Mainnet and prints the latest block summary.

`decode_calldata.py` encodes and decodes sample function calldata offline. Pass a function signature and existing calldata to decode a different call.

`read_transfers.py` reads recent ERC-20 or ERC-721 transfer events. It defaults to USDC on Base Mainnet and scans the two most recent blocks.

`offline_messages.py` hashes sample EIP-712 data and parses a sample Sign-In with Ethereum message offline.

`offline_token_reads.py` demonstrates ERC-20 metadata, pair reserves, token units, and Multicall3 using a simulated transport with fixed sample values. It does not make a network call.

`offline_protocol_reads.py` demonstrates offline ERC-4626 share math, sorted-pair Merkle proof verification, and ERC-2612 permit hashing. It does not make a network call.

- `offline_builder_reads.py`: offline EIP-191 personal-message hash and raw Uniswap V3 price.
- `offline_contract_data.py`: offline attestation data, Solidity storage, and simulated Basename, Safe, and Aerodrome reads.
