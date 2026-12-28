# BaseTipJar

`BaseTipJar.sol` is a small MIT-licensed tip jar for Base Mainnet (`8453`) and Base Sepolia (`84532`). It is a starter contract, not an audited product.

## Behavior

- The deployer becomes the immutable `owner`.
- `tip(string note)` and plain ETH transfers record the sender's tip and increase `totalTips`.
- A zero-value tip reverts with `ZeroAmount`.
- Notes longer than 280 bytes revert with `NoteTooLong`.
- `withdraw(address to)` sends the full contract balance to `to`. Only the owner can call it.
- Withdrawal is protected by a reentrancy guard. The recipient cannot be the zero address.
- Failed ETH transfers revert with `TransferFailed`.

## Events

- `TipReceived(address indexed from, uint256 amount, string note)`
- `Withdrawn(address indexed to, uint256 amount)`

## ABI

```json
[
  {"type":"constructor","inputs":[],"stateMutability":"nonpayable"},
  {"type":"receive","stateMutability":"payable"},
  {"type":"function","name":"tip","inputs":[{"name":"note","type":"string"}],"outputs":[],"stateMutability":"payable"},
  {"type":"function","name":"withdraw","inputs":[{"name":"to","type":"address"}],"outputs":[],"stateMutability":"nonpayable"},
  {"type":"function","name":"owner","inputs":[],"outputs":[{"name":"","type":"address"}],"stateMutability":"view"},
  {"type":"function","name":"totalTips","inputs":[],"outputs":[{"name":"","type":"uint256"}],"stateMutability":"view"},
  {"type":"function","name":"tipsOf","inputs":[{"name":"","type":"address"}],"outputs":[{"name":"","type":"uint256"}],"stateMutability":"view"},
  {"type":"event","name":"TipReceived","inputs":[{"name":"from","type":"address","indexed":true},{"name":"amount","type":"uint256","indexed":false},{"name":"note","type":"string","indexed":false}],"anonymous":false},
  {"type":"event","name":"Withdrawn","inputs":[{"name":"to","type":"address","indexed":true},{"name":"amount","type":"uint256","indexed":false}],"anonymous":false}
]
```

## Deploy

Compile with Solidity `0.8.24` or newer in the `0.8` series, then deploy the bytecode to Base Sepolia before using it on Base Mainnet. This repository does not broadcast transactions.
