# Examples

These scripts are read-only. They use public Base RPC endpoints and never load a private key.

Run them from the repository root after installing the package:

```bash
python -m pip install -e .
python examples/checksum_address.py 0x5810557e386229a169c330e99a032952f468dc49
python examples/read_block.py
```

`checksum_address.py` does not make a network call. `read_block.py` calls `eth_getBlockByNumber` on Base Mainnet and prints the latest block summary.
