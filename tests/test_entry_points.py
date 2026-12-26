"""Pin public imports and the synthetic history used for the README figures."""

from unittest.mock import Mock

import pandas as pd
import pytest

import option_chain_analytics as oca
from option_chain_analytics import data, option_chain
from option_chain_analytics.data import cboe
from option_chain_analytics.utils import roll_maturities


def test_history_matches_figure_inputs() -> None:
    history = oca.generate_simulated_options_history()
    frame = history.chain_ts
    times = history.get_timeindex()
    assert len(frame) == 15844
    assert len(times) == 42
    assert times[0] == pd.Timestamp('2026-01-05 21:00', tz='UTC')
    assert times[-1] == pd.Timestamp('2026-03-03 21:00', tz='UTC')
    assert frame.expiry.nunique() == 15
    assert frame.groupby('exchange_time').strike.nunique().eq(17).all()
    assert list(frame.columns) == [column.value for column in oca.SliceColumn]
    assert history.spot_data.close.iloc[0] == pytest.approx(99.10403787728836, rel=1e-10)
    assert history.spot_data.close.iloc[-1] == pytest.approx(104.8331541115213, rel=1e-10)
    assert frame.mark_iv.sum() == pytest.approx(3852.546496034275, rel=1e-10)
    repeat = oca.generate_simulated_options_history()
    pd.testing.assert_frame_equal(frame, repeat.chain_ts, check_exact=True)
    pd.testing.assert_frame_equal(history.spot_data, repeat.spot_data, check_exact=True)


def test_custom_history() -> None:
    history = oca.generate_simulated_options_history(ticker='demo',
                                                     value_times=[pd.Timestamp('2026-01-01')],
                                                     expiries=[pd.Timestamp('2026-01-02')],
                                                     strike_multipliers=[1.0],
                                                     term_slope=0.0)
    assert history.ticker == 'DEMO'
    assert len(history.chain_ts) == 2
    assert history.get_timeindex()[0] == pd.Timestamp('2026-01-01', tz='UTC')
    with pytest.raises(ValueError, match='-1'):
        oca.generate_simulated_options_history(strike_multipliers=[-1.0])


def test_provider_entry_point(monkeypatch: pytest.MonkeyPatch) -> None:
    panel = oca.generate_simulated_options_data(ticker='SPX')
    loader = Mock(return_value=dict(chain_ts=panel.chain_ts,
                                    spot_data=panel.spot_data,
                                    ticker=panel.ticker))
    monkeypatch.setattr(cboe, 'load_local_cboe_options_data', loader)
    result = oca.load_options_data(data_source=oca.DataSource.CBOE_LOCAL,
                                   ticker='SPX',
                                   start='2023-01-03')
    loader.assert_called_once_with(ticker='SPX',
                                   start='2023-01-03')
    assert isinstance(result, oca.OptionsDataDFs)
    assert result.ticker == 'SPX'
    pd.testing.assert_frame_equal(result.chain_ts, panel.chain_ts)
    pd.testing.assert_frame_equal(result.spot_data, panel.spot_data)
    with pytest.raises(TypeError):
        oca.load_options_data()
    with pytest.raises(ValueError, match='CBOE_LOCAL'):
        oca.load_options_data(data_source='CBOE_LOCAL',
                              ticker='SPX')


def test_root_entry_points() -> None:
    for name in ('ExecutionPriceType', 'load_options_data', 'generate_simulated_options_history',
                 'RollMaturitySelection', 'generate_roll_maturities', 'get_roll_maturity_slices_at_value_time',
                 'find_contract_from_strike_or_delta'):
        assert name in oca.__all__
        assert getattr(oca, name) is not None
    assert oca.generate_simulated_options_history is data.generate_simulated_options_history
    assert oca.find_contract_from_strike_or_delta is option_chain.find_contract_from_strike_or_delta
    assert oca.RollMaturitySelection is roll_maturities.RollMaturitySelection
    assert oca.generate_roll_maturities is roll_maturities.generate_roll_maturities
    assert oca.get_roll_maturity_slices_at_value_time is roll_maturities.get_roll_maturity_slices_at_value_time
