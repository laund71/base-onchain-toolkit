from base_toolkit.networks import (
    BASE_MAINNET,
    BASE_SEPOLIA,
    EAS,
    GAS_PRICE_ORACLE,
    L2_STANDARD_BRIDGE,
    SCHEMA_REGISTRY,
    WETH,
    get_network,
    list_networks,
)


def test_chain_ids():
    assert BASE_MAINNET.chain_id == 8453
    assert BASE_SEPOLIA.chain_id == 84532


def test_lookup_by_name_and_chain_id():
    assert get_network("base") is BASE_MAINNET
    assert get_network("BASE-MAINNET") is BASE_MAINNET
    assert get_network(8453) is BASE_MAINNET
    assert get_network("base-sepolia") is BASE_SEPOLIA
    assert get_network("sepolia") is BASE_SEPOLIA
    assert get_network(84532) is BASE_SEPOLIA


def test_unknown_network():
    try:
        get_network("ethereum")
    except KeyError as exc:
        assert "unknown network" in str(exc)
    else:
        raise AssertionError("expected KeyError")


def test_official_predeploys_match_on_both_networks():
    expected = {
        "GasPriceOracle": "0x420000000000000000000000000000000000000F",
        "EAS": "0x4200000000000000000000000000000000000021",
        "SchemaRegistry": "0x4200000000000000000000000000000000000020",
        "L2StandardBridge": "0x4200000000000000000000000000000000000010",
        "WETH": "0x4200000000000000000000000000000000000006",
    }
    for network in list_networks():
        for name, address in expected.items():
            assert network.predeploy(name) == address
    assert GAS_PRICE_ORACLE == expected["GasPriceOracle"]
    assert EAS == expected["EAS"]
    assert SCHEMA_REGISTRY == expected["SchemaRegistry"]
    assert L2_STANDARD_BRIDGE == expected["L2StandardBridge"]
    assert WETH == expected["WETH"]


def test_usdc_addresses_are_network_specific():
    assert BASE_MAINNET.token("USDC") == "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913"
    assert BASE_SEPOLIA.token("usdc") == "0x036CbD53842c5426634e7929541eC2318f3dCF7e"
    assert BASE_MAINNET.token("WETH") == WETH
    assert BASE_SEPOLIA.token("WETH") == WETH


def test_unknown_predeploy_and_token():
    for getter, bad in ((BASE_MAINNET.predeploy, "Nope"), (BASE_MAINNET.token, "DAI")):
        try:
            getter(bad)
        except KeyError:
            pass
        else:
            raise AssertionError("expected KeyError")


def test_rpc_urls_are_https():
    for network in list_networks():
        assert network.rpc_urls
        assert all(url.startswith("https://") for url in network.rpc_urls)
