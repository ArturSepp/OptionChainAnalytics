"""Regression checks for slice boundaries, panel lookups and provider directories."""

import os
from collections.abc import Callable
from dataclasses import replace

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import pytest

import option_chain_analytics as oca
from option_chain_analytics import local_path as lp
from option_chain_analytics.data import cboe, deribit, tardis


@pytest.fixture
def chain() -> oca.SlicesChain:
    """Reconstruct the first simulated observation."""
    panel = oca.generate_simulated_options_data()
    return oca.create_chain_at_time(options_data=panel,
                                    value_time=panel.get_timeindex()[0])


def test_contract_filter() -> None:
    panel = oca.generate_simulated_options_data()
    contracts = ['SYNTH-20240112-C-80', 'SYNTH-20240112-P-80']
    actual = panel.get_time_slice(timestamp=panel.get_timeindex()[0],
                                  contracts=contracts)
    assert sorted(actual.index) == contracts


def test_required_columns(chain: oca.SlicesChain) -> None:
    front = next(iter(chain.expiry_slices.values()))
    strict = replace(front, is_force_all_columns_data=True)
    extra = replace(strict, options_df=front.options_df.assign(source=1))
    assert 'source' in extra.options_df
    with pytest.raises(ValueError, match='delta'):
        replace(strict, options_df=front.options_df.drop(columns='delta'))


def test_provider_directories() -> None:
    assert cboe.CBOE_FILES_LOCAL_PATH == f"{lp.get_resource_path()}cboe_options{os.sep}"
    assert cboe.CBOE_CACHE_LOCAL_PATH == f"{lp.get_cache_path()}cboe_options{os.sep}"
    assert tardis.TARDIS_FILES_LOCAL_PATH == f"{lp.get_resource_path()}tardis{os.sep}"
    assert tardis.TARDIS_EOD_CACHE_LOCAL_PATH == f"{lp.get_cache_path()}tardis{os.sep}"
    assert deribit.DERIBIT_LOCAL_PATH == f"{lp.get_resource_path()}deribit{os.sep}"


@pytest.mark.parametrize('ticker', ['BTC', 'ETH'])
def test_deribit_parser_one_coin_per_contract(ticker: str) -> None:
    """Check that the BTC order increment does not scale a one-coin contract."""
    time = pd.Timestamp('2026-01-05 12:00', tz='UTC')
    expiry = time + pd.Timedelta(days=14)
    raw = pd.DataFrame({
        'kind': ['option', 'option'],
        'expiration_timestamp': int(expiry.timestamp() * 1000),
        'underlying_index': 'synthetic',
        'underlying_price': 100.0,
        'mark_price': 0.04,
        'best_bid_price': 0.03,
        'best_ask_price': 0.05,
        'best_bid_amount': 2.0,
        'best_ask_amount': 3.0,
        'mark_iv': 50.0,
        'bid_iv': 49.0,
        'ask_iv': 51.0,
        'greeks': [dict(delta=d, vega=0.1, theta=-0.2, gamma=0.04) for d in (0.52, -0.48)],
        'open_interest': 20.0,
        'stats': [{'volume': 5.0}, {'volume': 6.0}],
        'strike': 100.0,
        'option_type': ['call', 'put'],
        'min_trade_amount': 0.1,
    }, index=['synthetic-call', 'synthetic-put'])
    result = deribit.parse_deribit_options_data(df=raw,
                                               value_time=time,
                                               ticker=ticker)
    assert result['contract_size'].tolist() == [1.0, 1.0]
    assert result['mark_price'].tolist() == raw['mark_price'].tolist()


def test_deribit_archive_one_coin_per_contract(monkeypatch: pytest.MonkeyPatch) -> None:
    """Return one coin per BTC option while preserving the original archive frame."""
    options = pd.DataFrame({'contract_size': [0.1, 0.1],
                            'forward_price': [100.0, 101.0],
                            'mark_price': [0.04, 0.05]}, index=[3, 7])
    original = options.copy()
    perpetual = pd.DataFrame({'close': [100.0]})

    def read_archive(**kwargs: object) -> pd.DataFrame:
        return perpetual if 'file_name' in kwargs else options

    monkeypatch.setattr(deribit.qis, 'load_df_from_feather', read_archive)
    loaded = deribit.load_local_deribit_contract_ts_data(ticker='BTC')
    pd.testing.assert_frame_equal(loaded['chain_ts'], original.assign(contract_size=1.0), check_exact=True)
    pd.testing.assert_frame_equal(options, original, check_exact=True)
    pd.testing.assert_frame_equal(loaded['spot_data'], perpetual, check_exact=True)


def test_next_slice(chain: oca.SlicesChain) -> None:
    for days, expected in [(1, '12Jan2024'), (10, '19Jan2024'), (365, '16Feb2024')]:
        assert chain.get_next_slice_after_date(mat_date=chain.value_time + pd.Timedelta(days=days)) == expected
    empty = replace(chain, expiry_slices={})
    with pytest.raises(ValueError, match='empty'):
        empty.get_next_slice_after_date(mat_date=chain.value_time)


def test_spot_and_perpetual() -> None:
    panel = oca.generate_simulated_options_data()
    panel.spot_data['mark_price'] = panel.spot_data.close + 1.5
    times = panel.get_timeindex()
    pair = panel.get_spot_and_perp_price(value_time=times[0])
    assert all(isinstance(value, float) for value in pair)
    assert pair == tuple(panel.spot_data.loc[times[0], ['close', 'mark_price']])
    with pytest.raises(KeyError):
        panel.get_spot_and_perp_price(value_time=times[0] - pd.Timedelta(hours=1))
    spot, perp = panel.get_spot_and_perp_price(index=times)
    pd.testing.assert_series_equal(spot, panel.spot_data.close.reindex(times).rename(panel.ticker))
    pd.testing.assert_series_equal(perp, panel.spot_data.mark_price.reindex(times).rename(panel.ticker))


def test_removed_days_helper() -> None:
    with pytest.raises(ImportError):
        from option_chain_analytics.conventions import compute_days_to_maturity  # noqa: F401


def test_empty_slices_are_silent(chain: oca.SlicesChain, capsys: pytest.CaptureFixture[str]) -> None:
    front = next(iter(chain.expiry_slices.values()))
    empty = replace(front, options_df=front.options_df.iloc[:0])
    assert empty.get_call_slice().empty
    assert empty.get_put_slice().empty
    assert empty.get_joint_slice().empty
    assert capsys.readouterr().out == ''


def test_ewm_vol_at_or_before_requested_time() -> None:
    """Check annualised hourly volatility, including the first return and changes of span."""
    k = np.arange(400)
    index = pd.date_range('2026-01-05 00:00',
                          periods=400,
                          freq='h',
                          tz='UTC')
    close = 100.0 * np.exp(0.01 * np.sin(0.37 * k) + 0.0005 * k)
    data = oca.OptionsDataDFs(chain_ts=oca.generate_simulated_options_data().chain_ts,
                              spot_data=pd.DataFrame({'close': close}, index=index),
                              ticker='SYNTH')

    last = pytest.approx(0.24936372780382376, abs=1e-10)
    middle = pytest.approx(0.26103853012560674, abs=1e-10)
    assert data.get_ewm_vol(value_time=index[-1]) == last
    assert data.get_ewm_vol(value_time=index[200]) == middle
    assert data.get_ewm_vol(value_time=index[200] + pd.Timedelta(minutes=30)) == middle
    assert data.get_ewm_vol(value_time=index[-1] + pd.Timedelta(days=3)) == last
    assert np.isnan(data.get_ewm_vol(value_time=index[0]))
    assert data.get_ewm_vol(value_time=index[-1],
                            span=24) == pytest.approx(0.2459369503951142, abs=1e-10)
    assert data.get_ewm_vol(value_time=index[-1],
                            span=168) == last

    before = index[0] - pd.Timedelta(hours=1)
    with pytest.raises(ValueError) as error:
        data.get_ewm_vol(value_time=before)
    assert str(before) in str(error.value)
    assert str(index[0]) in str(error.value)


@pytest.mark.parametrize(('plot', 'bars'), [
    (oca.SlicesChain.plot_total_oi_in_maturity, 6),
    (oca.SlicesChain.plot_total_oi_in_strikes, 10),
])
@pytest.mark.parametrize(('is_usd', 'legend'), [
    (False, ['Puts total = 13,200', 'Calls total = 26,400']),
    (True, ['Puts total = 1,320,764', 'Calls total = 2,641,528']),
])
def test_open_interest_totals(plot: Callable[..., None],
                              bars: int,
                              is_usd: bool,
                              legend: list[str]) -> None:
    """Distinguish puts from calls in the legend for both contract and USD totals."""
    panel = oca.generate_simulated_options_data()
    quotes = panel.chain_ts.copy()
    quotes.loc[quotes['optiontype'] == 'C', 'open_interest'] *= 2
    data = oca.OptionsDataDFs(chain_ts=quotes,
                              spot_data=panel.spot_data,
                              ticker=panel.ticker)
    chain = oca.create_chain_at_time(options_data=data,
                                     value_time=data.get_timeindex()[0])
    fig, ax = plt.subplots()
    try:
        plot(chain,
             is_usd=is_usd,
             ax=ax)
        assert [text.get_text() for text in ax.get_legend().get_texts()] == legend
        assert len(ax.patches) == bars
    finally:
        plt.close(fig)
