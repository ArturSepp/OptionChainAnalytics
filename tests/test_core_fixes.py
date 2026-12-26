"""Regression checks for slice boundaries, panel lookups and provider directories."""

import os
from dataclasses import replace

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
