# base-onchain-toolkit

Zero-dependency Python 3 and Solidity starter toolkit for builders on **Base Mainnet** (`8453`) and **Base Sepolia** (`84532`).

The Python package uses only the standard library. It talks to public JSON-RPC endpoints, encodes a small set of ERC-20 calls, reads ETH and token balances, estimates Base fees, and checks published Base Guild Onchain thresholds. A minimal tip-jar contract lives in `contracts/`.

## Status

Scaffold only. Network metadata, the RPC client, ABI helpers, balance readers, the fee estimator, the Guild checker, the tip jar, and the CLI land in later commits.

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

## License

MIT. See [LICENSE](LICENSE).
