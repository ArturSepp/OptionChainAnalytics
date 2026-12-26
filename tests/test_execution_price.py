"""Hand-calculated execution prices, costs and compatibility at the public API."""

import warnings

import numpy as np
import pandas as pd
import pytest

import option_chain_analytics as oca
from option_chain_analytics import ExecutionPriceType as Price


@pytest.fixture
def quotes() -> tuple[pd.DataFrame, pd.Series]:
    """Return three contracts in coin units with two USD per coin."""
    sizes = pd.Series([1, 1, -2], index=['c1', 'c2', 'c3'])
    data = pd.DataFrame(
        {'bid_price': [1.00, np.nan, 0.30],
         'ask_price': [1.20, 0.50, 0.40],
         'mark_price': [1.05, 0.45, 0.36],
         'usd_multiplier': 2.0},
        index=sizes.index,
    )
    return data, sizes


@pytest.mark.parametrize('policy,charge,price,cost', [
    (Price.MARK, None, [1.05, 0.45, 0.36], [0, 0, 0]),
    (Price.MID, None, [1.10, 0.45, 0.35], [0.05, 0, 0.01]),
    (Price.BID_ASK, None, [1.20, 0.50, 0.30], [0.15, 0.05, 0.06]),
    (Price.MARK, 0.01, [1.0605, 0.4545, 0.3564], [0.0105, 0.0045, 0.0036]),
    (Price.BID_ASK, 0.01, [1.212, 0.505, 0.297], [0.162, 0.055, 0.063]),
])
def test_hand_prices(quotes: tuple[pd.DataFrame, pd.Series],
                     policy: Price,
                     charge: float | None,
                     price: list[float],
                     cost: list[float]) -> None:
    data, sizes = quotes
    result = oca.get_contract_execution_price(contract_data=data.iloc[::-1],
                                              num_contracts=sizes,
                                              traded_premium_charge=charge,
                                              execution_price_type=policy)
    for series, values in zip(result, (price, np.multiply(price, 2), cost, np.multiply(cost, 2)), strict=True):
        pd.testing.assert_series_equal(series, pd.Series(values, index=sizes.index, dtype=float), atol=1e-12, rtol=0)


@pytest.mark.parametrize('flag,policy', [(False, Price.MARK), (True, Price.BID_ASK)])
@pytest.mark.parametrize('charge', [None, 0.01])
def test_legacy_prices(quotes: tuple[pd.DataFrame, pd.Series],
                       flag: bool,
                       policy: Price,
                       charge: float | None) -> None:
    data, sizes = quotes
    with warnings.catch_warnings():
        warnings.simplefilter('error', DeprecationWarning)
        expected = oca.get_contract_execution_price(data, sizes,
                                                    traded_premium_charge=charge,
                                                    execution_price_type=policy)
        variants = [oca.get_contract_execution_price(data, sizes, flag, charge),
                    oca.get_contract_execution_price(data, sizes, flag, charge, policy)]
        if not flag:
            variants.append(oca.get_contract_execution_price(data, sizes, traded_premium_charge=charge))
    for variant in variants:
        for actual, reference in zip(variant, expected, strict=True):
            pd.testing.assert_series_equal(actual, reference, check_exact=True)


def test_policy_validation(quotes: tuple[pd.DataFrame, pd.Series]) -> None:
    data, sizes = quotes
    with pytest.raises(ValueError, match='True.*MARK'):
        oca.get_contract_execution_price(data, sizes, True, execution_price_type=Price.MARK)
    with pytest.raises(ValueError, match='False.*MID'):
        oca.get_contract_execution_price(data, sizes, False, execution_price_type=Price.MID)
    with pytest.raises(ValueError, match='bad'):
        oca.get_contract_execution_price(data, sizes, execution_price_type='bad')


def test_nonfinite_quotes(quotes: tuple[pd.DataFrame, pd.Series]) -> None:
    data, sizes = quotes
    data.loc['c1', 'ask_price'] = np.inf
    data.loc['c3', 'bid_price'] = np.nan
    mid = oca.get_contract_execution_price(data, sizes, execution_price_type=Price.MID)
    np.testing.assert_array_equal(mid[0], data.mark_price)
    at_side = oca.get_contract_execution_price(data, sizes, execution_price_type=Price.BID_ASK)
    assert all(np.isnan(series.loc['c3']) for series in at_side)


def test_slice_and_chain_prices() -> None:
    panel = oca.generate_simulated_options_data()
    chain = oca.create_chain_at_time(options_data=panel,
                                     value_time=panel.get_timeindex()[0])
    front = next(iter(chain.expiry_slices.values()))
    data = front.options_df.copy()
    data['mark_price'] = data.bid_price + 0.25 * (data.ask_price - data.bid_price)
    data['usd_multiplier'] = 2.0
    front = oca.ExpirySlice(options_df=data,
                            undelying_data=front.undelying_data)
    midpoint = 0.5 * (data.bid_price + data.ask_price)
    np.testing.assert_allclose(front.get_mid_bid_ask(), midpoint * 2, atol=1e-12, rtol=0)
    assert not np.allclose(front.get_mid_bid_ask(), front.get_usd_mark())
    chain.options_df = data
    contract = (data.ask_price - data.bid_price).idxmax()
    row = data.loc[contract]
    assert chain.get_contract_execution_price(contract, 1)[0] == row.ask_price
    assert chain.get_contract_execution_price(contract, 0)[0] == row.bid_price
    assert chain.get_contract_execution_price(contract, -1, False) == (row.mark_price, 0.0)
    price, cost = chain.get_contract_execution_price(contract, -1, True, True, Price.MID)
    assert price == 2 * midpoint.loc[contract]
    assert cost == 2 * abs(midpoint.loc[contract] - row.mark_price)
