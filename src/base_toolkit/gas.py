"""Estimate Base transaction fees from L2 gas price and the GasPriceOracle.

Base charges an L2 execution fee plus an L1 data fee, and may add an operator
fee. See https://docs.base.org/base-chain/network-information/network-fees

The L1 component is read from the GasPriceOracle predeploy at
0x420000000000000000000000000000000000000F:

- getL1FeeUpperBound(uint256 txSize) for an unsigned size upper bound
- getL1Fee(bytes) for an unsigned RLP-encoded transaction
- getOperatorFee(uint256 gasUsed) when the network exposes it
"""

from __future__ import annotations

from dataclasses import dataclass

from base_toolkit.abi import decode_uint256, encode_bytes_call, encode_uint_call
from base_toolkit.rpc import RpcClient, RpcError

GAS_PRICE_ORACLE = "0x420000000000000000000000000000000000000F"
SELECTOR_GET_L1_FEE = "49948e0e"
SELECTOR_GET_L1_FEE_UPPER_BOUND = "f1c7a58b"
SELECTOR_GET_OPERATOR_FEE = "275aedd2"
SELECTOR_L1_BASE_FEE = "519b4bd3"


@dataclass(frozen=True)
class FeeEstimate:
    gas_limit: int
    l2_gas_price_wei: int
    l2_execution_fee_wei: int
    l1_data_fee_wei: int
    operator_fee_wei: int
    l1_method: str

    @property
    def total_wei(self) -> int:
        return self.l2_execution_fee_wei + self.l1_data_fee_wei + self.operator_fee_wei


def _oracle_uint(client: RpcClient, data: str) -> int:
    return decode_uint256(client.eth_call(GAS_PRICE_ORACLE, data))


def l1_fee_upper_bound(client: RpcClient, unsigned_tx_size: int) -> int:
    """Upper-bound L1 data fee for an unsigned transaction byte length."""
    if unsigned_tx_size < 0:
        raise ValueError("unsigned transaction size must be non-negative")
    return _oracle_uint(
        client,
        encode_uint_call(SELECTOR_GET_L1_FEE_UPPER_BOUND, unsigned_tx_size),
    )


def l1_fee_for_unsigned_tx(client: RpcClient, unsigned_tx: bytes) -> int:
    """L1 data fee estimate for an unsigned RLP-encoded transaction."""
    if not unsigned_tx:
        raise ValueError("unsigned transaction bytes are required")
    return _oracle_uint(client, encode_bytes_call(SELECTOR_GET_L1_FEE, unsigned_tx))


def operator_fee(client: RpcClient, gas_used: int) -> int:
    """Operator fee for gas_used, or 0 if the predeploy does not expose it."""
    if gas_used < 0:
        raise ValueError("gas used must be non-negative")
    try:
        return _oracle_uint(client, encode_uint_call(SELECTOR_GET_OPERATOR_FEE, gas_used))
    except RpcError:
        return 0


def estimate_fees(
    client: RpcClient,
    gas_limit: int,
    unsigned_tx_size: int | None = None,
    unsigned_tx: bytes | None = None,
) -> FeeEstimate:
    """Estimate L2 execution, L1 data, and operator fees in wei.

    Pass unsigned_tx for the tighter getL1Fee estimate, or unsigned_tx_size
    for the getL1FeeUpperBound estimate. If neither is given, the L1 fee is
    estimated from a 110-byte unsigned size, a typical simple transfer.
    """
    if gas_limit <= 0:
        raise ValueError("gas limit must be positive")
    if unsigned_tx is not None and unsigned_tx_size is not None:
        raise ValueError("pass unsigned_tx or unsigned_tx_size, not both")

    gas_price = client.gas_price()
    l2_fee = gas_limit * gas_price

    if unsigned_tx is not None:
        l1_fee = l1_fee_for_unsigned_tx(client, unsigned_tx)
        method = "getL1Fee"
    else:
        size = 110 if unsigned_tx_size is None else unsigned_tx_size
        l1_fee = l1_fee_upper_bound(client, size)
        method = "getL1FeeUpperBound"

    op_fee = operator_fee(client, gas_limit)
    return FeeEstimate(
        gas_limit=gas_limit,
        l2_gas_price_wei=gas_price,
        l2_execution_fee_wei=l2_fee,
        l1_data_fee_wei=l1_fee,
        operator_fee_wei=op_fee,
        l1_method=method,
    )
