"""Numerical and point-in-time checks for the rolled volatility and skew query."""

from dataclasses import replace
from unittest.mock import patch

import numpy as np
import pandas as pd
import pytest

import option_chain_analytics as oca

COLUMNS = ['observation_time', 'expiry_id', 'expiry', 'dte', 'atm_vol', 'skew']


@pytest.fixture(scope='module')
def history() -> oca.OptionsDataDFs:
    """Return the deterministic 42-day EOD panel."""
    return oca.generate_simulated_options_history()


@pytest.fixture
def short_chains() -> dict[pd.Timestamp, oca.SlicesChain]:
    """Return the two observations used to test equality at the roll boundary."""
    panel = oca.generate_simulated_options_data()
    return oca.create_chain_timeseries(options_data=panel,
                                       dates_schedule=panel.get_timeindex(),
                                       time_selection='exact')


def test_daily_and_prefix(history: oca.OptionsDataDFs) -> None:
    chains = oca.create_chain_timeseries(options_data=history,
                                         dates_schedule=history.get_timeindex(),
                                         time_selection='exact')
    result = oca.compute_atm_vol_skew_timeseries(chains=dict(reversed(chains.items())))
    assert list(result.columns) == COLUMNS
    assert result.index.name == 'value_time'
    assert result.index.equals(history.get_timeindex())
    assert (result.observation_time == result.index).all()
    assert len(result) == 42
    assert result.expiry_id.nunique() == 9
    assert result.dte.between(7, 11).all()
    assert result['skew'].notna().all()
    assert list(result.expiry_id.iloc[[0, -1]]) == ['16Jan2026', '13Mar2026']
    np.testing.assert_allclose(
        result[['dte', 'atm_vol', 'skew']].iloc[[0, -1]],
        [[11, 0.24113687936367598, -0.20199999999999987], [10, 0.244000837240843, -0.21956545719317758]],
        atol=1e-10,
        rtol=0,
    )
    np.testing.assert_allclose(result[['atm_vol', 'skew']].mean(),
                               [0.23369777744629952, -0.2213529202155303],
                               atol=1e-10,
                               rtol=0)
    prefix = oca.compute_atm_vol_skew_timeseries(chains=dict(list(chains.items())[:20]))
    pd.testing.assert_frame_equal(prefix, result.iloc[:20], check_exact=True)


def test_seven_day_boundary(short_chains: dict[pd.Timestamp, oca.SlicesChain]) -> None:
    result = oca.compute_atm_vol_skew_timeseries(chains=short_chains)
    assert list(result.expiry_id) == ['12Jan2024', '19Jan2024']
    np.testing.assert_allclose(
        result[['dte', 'atm_vol', 'skew']],
        [[7.333333333333333, 0.20569386432107858, -0.12000000000000034],
         [7.0, 0.20675645151875283, -0.12000000000000005]],
        atol=1e-10,
        rtol=0,
    )


def test_previous_schedule(history: oca.OptionsDataDFs) -> None:
    chains = oca.create_chain_timeseries(options_data=history,
                                         time_period=history.get_start_end_date(),
                                         freq='W-FRI',
                                         hour_offset=22)
    result = oca.compute_atm_vol_skew_timeseries(chains=chains)
    assert len(result) == 8
    assert (result.observation_time.dt.hour == 21).all()
    assert (result.observation_time < result.index).all()
    assert result.index[0] == pd.Timestamp('2026-01-09 22:00', tz='UTC')
    first = result.iloc[0]
    assert first.expiry_id == '23Jan2026'
    assert first.dte == pytest.approx(13.958333333333334, abs=1e-10)
    assert first.atm_vol == pytest.approx(0.24588370463968284, abs=1e-10)


def test_empty_and_invalid(short_chains: dict[pd.Timestamp, oca.SlicesChain]) -> None:
    for frame in (oca.compute_atm_vol_skew_timeseries({}),
                  oca.compute_atm_vol_skew_timeseries(short_chains, days_before_roll=400)):
        assert frame.empty and list(frame.columns) == COLUMNS
        assert isinstance(frame.index, pd.DatetimeIndex)
        assert frame.index.name == 'value_time'
    with pytest.raises(ValueError, match='-1'):
        oca.compute_atm_vol_skew_timeseries(short_chains, days_before_roll=-1)
    for delta in (0, 0.5, np.nan):
        with pytest.raises(ValueError, match='delta'):
            oca.compute_atm_vol_skew_timeseries(short_chains, delta=delta)
    time, chain = next(iter(short_chains.items()))
    with pytest.raises(ValueError, match='observation_time'):
        oca.compute_atm_vol_skew_timeseries({time: replace(chain, value_time=time + pd.Timedelta(seconds=1))})


@pytest.mark.parametrize('bad_value', [None, np.inf, np.nan])
def test_unavailable_values(short_chains: dict[pd.Timestamp, oca.SlicesChain], bad_value: float | None) -> None:
    time, chain = next(iter(short_chains.items()))
    with patch.object(chain, 'get_atm_vol', return_value=bad_value):
        result = oca.compute_atm_vol_skew_timeseries(short_chains)
        assert len(result) == 1 and time not in result.index
    with patch.object(chain, 'get_skew', return_value=bad_value):
        result = oca.compute_atm_vol_skew_timeseries(short_chains)
        assert len(result) == 2 and pd.isna(result.loc[time, 'skew'])
