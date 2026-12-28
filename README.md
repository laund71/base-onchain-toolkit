# base-onchain-toolkit

Zero-dependency Python 3 and Solidity starter toolkit for builders on **Base Mainnet** (`8453`) and **Base Sepolia** (`84532`).

The Python package uses only the standard library. It talks to public JSON-RPC endpoints, encodes a small set of ERC-20 calls, reads ETH and token balances, estimates Base fees, and checks published Base Guild Onchain thresholds. A minimal tip-jar contract lives in `contracts/`.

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
```

`networks` prints chain ids, public RPC URLs, official predeploys, and USDC/WETH addresses.

`gas` estimates the L2 execution fee from `eth_gasPrice` and the L1 data fee from the GasPriceOracle predeploy (`getL1FeeUpperBound`). It also reads the operator fee when that method is available.

`guild-check` is read-only. It compares a transaction count, days since the last transaction, and USD holdings with the Base Guild Onchain thresholds: Active on Base (a transaction within 30 days), transaction tiers 10 / 50 / 100 / 1,000, and holding tiers $1+ / $100+ / $1,000+. An outgoing nonce is a lower bound, not a Guild verdict.

## Library layout

| Module | Purpose |
| --- | --- |
| `base_toolkit.networks` | Base Mainnet and Base Sepolia metadata and addresses |
| `base_toolkit.rpc` | JSON-RPC client with endpoint fallback, plus wei/gwei helpers |
| `base_toolkit.abi` | ABI helpers for `balanceOf`, `allowance`, `decimals`, `symbol`, and `totalSupply` |
| `base_toolkit.balances` | ETH and ERC-20 balance and allowance reads |
| `base_toolkit.gas` | L2 execution, L1 data, and operator fee estimates |
| `base_toolkit.guild` | Read-only Base Guild Onchain threshold checks |
| `contracts/BaseTipJar.sol` | Minimal owner-withdraw tip jar |

## Contracts

See [contracts/README.md](contracts/README.md) for `BaseTipJar` behavior and ABI notes.

## License

MIT. See [LICENSE](LICENSE).
