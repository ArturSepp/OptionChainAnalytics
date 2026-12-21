"""Synthetic inverse option history with explicit UTC windows and boundary prints."""

import numpy as np
import pandas as pd
import pytest

from option_chain_analytics import generate_simulated_options_data
from option_chain_analytics.data.deribit_history.inputs import read_history_inputs


@pytest.fixture
def frames():
    """Use two contracts per strike from a simulated chain, with a short non-weekly window."""
    clock = pd.date_range('2024-01-02 05:00', periods=4, freq='h', tz='UTC')
    entry, expiry = clock[0], clock[-1]
    data = generate_simulated_options_data(
        ticker='BTC', value_times=[entry], expiries=[expiry], spot_prices=[100.0],
        strike_multipliers=[1.0, 1.01], rate=0.0, dividend_yield=0.0,
    )
    candidates, trades = [], []
    for strike, group in data.chain_ts.groupby('strike', sort=False):
        pair = dict(entry=entry, expiry=expiry, strike=strike)
        stem = f'BTC-2JAN24-{strike:g}'
        candidates.append(dict(**pair, call=stem + '-C', put=stem + '-P', forward_price=100.0,
                               forward_source=entry - pd.Timedelta(seconds=3)))
        for seq, row in enumerate(group.itertuples(), start=1):
            trades.append(dict(**pair, contract=stem + '-' + row.optiontype, trade_seq=seq,
                               trade_time=entry - pd.Timedelta(milliseconds=1), amount=1.0,
                               price=row.mark_price / row.forward_price, mark_price=row.mark_price / row.forward_price,
                               index_price=row.spot_price, trade_iv_pct=100 * row.mark_iv))
    trades.append(dict(trades[0], trade_seq=3, trade_time=entry, trade_iv_pct=0.0, mark_price=0.0))
    market = pd.DataFrame(
        dict(index_price=100.0, interest_1h=[0.0, -0.0001, 0.0001, 0.0], last_price=101.0,
             perp_mark_price=[100.1, np.nan, np.nan, 100.2], delivery_price=[np.nan, np.nan, np.nan, 100.0]),
        index=clock,
    )
    return dict(ticker='BTC', candidates=pd.DataFrame(candidates), trades=pd.DataFrame(trades),
                market=market, clock=clock)


def test_preserve_input_order_and_raw_prints(frames):
    frames['candidates'] = frames['candidates'].iloc[::-1]
    frames['trades'] = frames['trades'].iloc[[4, 2, 0, 1, 3]]
    frames['trades']['trade_time'] = frames['trades'].trade_time.dt.tz_convert('Asia/Tokyo')
    frames['market'].index = frames['clock'].tz_convert('Europe/Zurich')
    ds = read_history_inputs(**frames)
    assert ds.candidates.strike.tolist() == [101, 100]
    assert ds.trades.contract.tolist() == frames['trades'].contract.tolist()
    assert ds.trades.optiontype.tolist() == ds.trades.contract.str[-1].tolist()
    assert ds.trades.trade_time.dtype == 'datetime64[ns, UTC]'
    assert ds.trades.trade_time.iloc[0] == ds.candidates.entry.iloc[0]
    assert ds.trades.trade_iv.iloc[0] == ds.trades.mark_price.iloc[0] == 0.0
    assert ds.trades.trade_time.duplicated().sum() == 3
    np.testing.assert_array_equal(ds.trades.trade_iv, frames['trades'].trade_iv_pct * 0.01)
    assert ds.market.index.equals(frames['clock'].as_unit('ns'))
    assert ds.market.perp_mark_price.isna().tolist() == [False, True, True, False]
    assert ds.market.delivery_price.isna().tolist() == [True, True, True, False]
    assert ds.market.interest_1h.tolist() == [0.0, -0.0001, 0.0001, 0.0]
    assert 'trade_iv' not in frames['trades']
    assert str(frames['trades'].trade_time.dt.tz) == 'Asia/Tokyo'


def test_identity_includes_entry_window(frames):
    for name in ('candidates', 'trades'):
        other = frames[name].copy()
        other['entry'] = frames['clock'][1]
        frames[name] = pd.concat([frames[name], other], ignore_index=True)
    ds = read_history_inputs(**frames)
    assert len(ds.candidates) == 4 and len(ds.trades) == 10


@pytest.mark.parametrize(('name', 'column', 'value'), [
    ('candidates', 'call', 'ETH-2JAN24-100-C'),
    ('candidates', 'put', 'BTC-2JAN24-101-P'),
    ('candidates', 'call', 'BTC-3JAN24-100-C'),
    ('candidates', 'put', 'BTC-2JAN24-100-C'),
    ('candidates', 'forward_price', 0.0),
    ('trades', 'contract', 'BTC-2JAN24-101-C'),
    ('trades', 'strike', 91.0),
    ('trades', 'amount', 0.0),
    ('trades', 'trade_seq', -1),
    ('trades', 'index_price', np.inf),
    ('market', 'interest_1h', np.nan),
    ('market', 'perp_mark_price', -1.0),
])
def test_malformed_values(frames, name, column, value):
    frames[name].loc[frames[name].index[0], column] = value
    with pytest.raises(ValueError):
        read_history_inputs(**frames)


@pytest.mark.parametrize('name', ['candidates', 'trades', 'market'])
def test_reject_missing_and_duplicate_keys(frames, name):
    original = frames[name]
    frames[name] = original.drop(columns='index_price' if name == 'market' else 'entry')
    with pytest.raises(ValueError, match='missing'):
        read_history_inputs(**frames)
    frames[name] = pd.concat([original, original.iloc[:1]])
    with pytest.raises(ValueError):
        read_history_inputs(**frames)


def test_reject_ambiguous_same_millisecond_order(frames):
    frames['trades'].loc[1, 'trade_seq'] = frames['trades'].trade_seq.iloc[0]
    with pytest.raises(ValueError, match='ambiguous'):
        read_history_inputs(**frames)


@pytest.mark.parametrize(('name', 'column'), [
    ('trades', 'trade_time'), ('candidates', 'entry'), ('candidates', 'expiry'), ('candidates', 'forward_source'),
])
def test_reject_naive_timestamps(frames, name, column):
    frames[name][column] = frames[name][column].dt.tz_localize(None)
    with pytest.raises(ValueError, match='timezone'):
        read_history_inputs(**frames)


@pytest.mark.parametrize('which', ['expiry', 'forward_source', 'trade_time'])
def test_reject_invalid_time_boundaries(frames, which):
    if which == 'trade_time':
        frames['trades'].loc[0, which] = frames['clock'][-1]
    else:
        frames['candidates'].loc[0, which] = frames['clock'][0]
    with pytest.raises(ValueError):
        read_history_inputs(**frames)


@pytest.mark.parametrize('which', ['interior', 'first', 'last', 'naive', 'clock', 'reversed'])
def test_hourly_coverage(frames, which):
    if which == 'naive':
        frames['market'].index = frames['clock'].tz_localize(None)
    elif which == 'clock':
        frames['clock'] = frames['clock'].delete(1)
        frames['market'] = frames['market'].iloc[[0, 2, 3]]
    elif which == 'reversed':
        frames['market'] = frames['market'].iloc[::-1]
    else:
        frames['market'] = frames['market'].drop(frames['clock'][{'first': 0, 'interior': 1, 'last': -1}[which]])
    with pytest.raises(ValueError):
        read_history_inputs(**frames)


def test_missing_symbol_rejected(frames):
    frames['candidates']['call'] = frames['candidates'].call.astype('string')
    frames['candidates'].loc[0, 'call'] = pd.NA
    with pytest.raises(ValueError, match='symbol'):
        read_history_inputs(**frames)


def test_one_expiry_per_symbol_across_windows(frames):
    later = frames['candidates'].copy()
    later['entry'] = frames['clock'][1]
    later['expiry'] -= pd.Timedelta(hours=1)
    frames['candidates'] = pd.concat([frames['candidates'], later], ignore_index=True)
    with pytest.raises(ValueError, match='multiple expiries'):
        read_history_inputs(**frames)


def test_eth_and_unfiltered_trade_iv(frames):
    frames['ticker'] = 'ETH'
    for name in ['call', 'put']:
        pairs = frames['candidates']
        pairs[name] = pairs[name].str.replace('BTC-', 'ETH-', regex=False)
    trades = frames['trades']
    trades['contract'] = trades.contract.str.replace('BTC-', 'ETH-', regex=False)
    trades.loc[0, 'trade_iv_pct'] = 999.0
    ds = read_history_inputs(**frames)
    assert ds.ticker == 'ETH' and len(ds.trades) == len(trades)
    assert ds.trades.trade_iv.iloc[0] == 9.99


def test_unexpected_fields_rejected(frames):
    frames['candidates']['future_return'] = 0.5
    with pytest.raises(ValueError, match='unexpected'):
        read_history_inputs(**frames)


def test_reject_duplicate_sequence_at_different_time(frames):
    trades = frames['trades']
    trades.loc[4, 'trade_seq'] = trades.loc[0, 'trade_seq']
    with pytest.raises(ValueError, match='repeated trade'):
        read_history_inputs(**frames)
