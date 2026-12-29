# Examples

These scripts are read-only. They use public Base RPC endpoints and never load a private key.

Run them from the repository root after installing the package:

```bash
python -m pip install -e .
python examples/checksum_address.py 0x5810557e386229a169c330e99a032952f468dc49
python examples/read_block.py
python examples/decode_calldata.py
python examples/read_transfers.py WETH --network base --blocks 2
```

`checksum_address.py` does not make a network call. `read_block.py` calls `eth_getBlockByNumber` on Base Mainnet and prints the latest block summary.

`decode_calldata.py` encodes and decodes sample function calldata offline. Pass a function signature and existing calldata to decode a different call.

`read_transfers.py` reads recent ERC-20 or ERC-721 transfer events. It defaults to USDC on Base Mainnet and scans the two most recent blocks.
