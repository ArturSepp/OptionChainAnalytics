"""Synthetic point-in-time and numerical tests for offline inverse marks."""

from dataclasses import replace

import numpy as np
import pandas as pd
import pytest
import vanilla_option_pricers as vop

from option_chain_analytics import generate_simulated_options_data
from option_chain_analytics.data.deribit_history.inputs import read_history_inputs
from option_chain_analytics.data.deribit_history.marks import POLICY, infer_trade_marks, reconstruct_deribit_history
from option_chain_analytics.option_chain import SliceColumn
from option_chain_analytics.option_data import OptionsDataDFs


def sample(ticker='BTC', *, lookback=pd.Timedelta(milliseconds=1), strike_number=0):
    clock = pd.date_range('2024-01-02 05:00', periods=5, freq='h', tz='UTC').as_unit('ns')
    entry, expiry = clock[0], clock[-1]
    sim = generate_simulated_options_data(
        ticker=ticker, value_times=[entry], expiries=[expiry], spot_prices=[100.0],
        strike_multipliers=[1.0, 1.01], rate=0.0, dividend_yield=0.0,
    )
    strike = sorted(sim.chain_ts.strike.unique())[strike_number]
    pair = dict(entry=entry, expiry=expiry, strike=strike)
    stem = f'{ticker}-2JAN24-{strike:g}'
    candidates = pd.DataFrame([dict(**pair, call=stem + '-C', put=stem + '-P', forward_price=101.5,
                                    forward_source=entry - pd.Timedelta(seconds=3))])

    def trade(time, seq, side, forward=101.0, iv=0.6, mark_vol=0.55):
        t = (expiry - time) / pd.Timedelta(days=365)
        price = vop.compute_bsm_vanilla_price(forward, strike, t, iv, side) / forward
        mark = vop.compute_bsm_vanilla_price(forward, strike, t, mark_vol, side) / forward
        return dict(**pair, contract=stem + '-' + side, trade_time=time, trade_seq=seq,
                    index_price=100.0, amount=1.0, price=price, mark_price=mark, trade_iv_pct=iv * 100)

    prior = entry - lookback
    trades = pd.DataFrame([
        trade(entry, 12, 'C', forward=99.0, mark_vol=0.7),
        trade(prior, 11, 'P'),
        trade(prior, 10, 'C', mark_vol=0.4),
        dict(trade(clock[1], 13, 'P'), mark_price=0.0),
        trade(clock[2], 14, 'P', forward=100.0, mark_vol=0.8),
    ])
    market = pd.DataFrame(dict(
        index_price=[100., 100.5, 101., 99., 98.], last_price=[101., 101., 102., 100., 99.],
        perp_mark_price=[100.2, np.nan, np.nan, np.nan, 99.1], delivery_price=[np.nan] * 4 + [97.],
        interest_1h=[.001, -.001, 0., .002, -.002], interest_8h=.08,
    ), index=clock)
    return read_history_inputs(ticker=ticker, candidates=candidates, trades=trades, market=market, clock=clock)


def test_strict_prior_across_sides_and_invalid_last_print():
    data = sample()
    result = reconstruct_deribit_history(data)
    trace = result.provenance
    assert trace.trade_seq.tolist() == [11, 12, 12, 14] * 2
    assert trace.source_side.tolist() == [-1, 1, 1, -1] * 2
    assert (trace.source_time < trace.exchange_time).all()
    assert trace.age_hr.tolist() == [1 / 3600000, 1., 2., 1.] * 2
    assert trace.entry_override.tolist() == [True, False, False, False] * 2
    assert trace.forward_source.iloc[0] == data.candidates.forward_source.iloc[0]
    assert trace.forward_source.iloc[1] == data.market.index[0]
    assert trace.estimated.all() and trace.policy.eq(POLICY).all()
    assert not trace.duplicated(['ticker', 'exchange_time', 'contract']).any()
    assert result.chain_ts.groupby('exchange_time').mark_iv.nunique().eq(1).all()
    np.testing.assert_allclose(result.chain_ts.mark_iv, [.55, .7, .7, .8] * 2, rtol=0, atol=3e-8)


@pytest.mark.parametrize(('ticker', 'size'), [('BTC', 1.0), ('ETH', 1.)])
def test_pricing_units_forward_decay_and_settlement(ticker, size):
    data = sample(ticker)
    result = reconstruct_deribit_history(data)
    assert set(result.as_options_data()) == {'ticker', 'chain_ts', 'spot_data'}
    options = OptionsDataDFs(**result.as_options_data())
    chain, spot = options.chain_ts, options.spot_data
    assert options.ticker == ticker and result.manifest['option_rows'] == 8
    assert list(chain) == [c.value for c in SliceColumn]
    assert chain.exchange_time.dtype == chain.expiry.dtype == 'datetime64[ns, UTC]'
    assert chain.mat_id.eq(chain.expiry.iloc[0].strftime('%d%b%Y')).all() and chain.underlying_index.eq(f'{ticker}-2JAN24').all()
    assert chain.contract_size.eq(size).all() and chain.discount.eq(1).all()
    assert chain[['bid_price', 'ask_price', 'bid_iv', 'ask_iv', 'bid_size', 'ask_size', 'volume',
                  'open_interest', 'vega', 'theta', 'gamma']].isna().all().all()
    assert chain.forward_price.equals(chain.usd_multiplier)
    assert chain.exchange_time.max() == spot.index[-2] and spot.index.equals(data.market.index)
    assert (chain.exchange_time < chain.expiry).all()
    np.testing.assert_array_equal(chain.spot_price, spot.index_price.loc[chain.exchange_time])
    np.testing.assert_array_equal(chain.ttm, np.array([4., 3., 2., 1.] * 2) / 8760)
    np.testing.assert_allclose(chain.forward_price, [101.5, 100.5 * .9925, 101 * .995, 99.] * 2,
                               rtol=0, atol=3e-9)
    assert (chain.mark_price >= 0).all()
    for row in chain.itertuples():
        f, k, t, iv, right = row.forward_price, row.strike, row.ttm, row.mark_iv, row.optiontype
        assert row.mark_price == vop.compute_bsm_vanilla_price(f, k, t, iv, right) / f
        assert row.delta == vop.compute_bsm_vanilla_delta(t, f, k, iv, right)
    assert spot.close.equals(data.market.index_price)
    assert spot.perp_observed.tolist() == [True, False, False, False, True]
    assert spot.mark_price.tolist() == [100.2, 101., 102., 100., 99.1]
    assert not spot.funding_proxy.any()
    pd.testing.assert_frame_equal(spot[data.market.columns], data.market)


def test_all_inversions_and_rejection_reasons():
    trades = sample().trades
    result = infer_trade_marks(trades)
    pd.testing.assert_frame_equal(result[list(trades)], trades)
    np.testing.assert_allclose(result.inferred_forward, [99., 101., 101., 101., 100.], rtol=0, atol=3e-9)
    assert result.eligible.tolist() == [True, True, True, False, True]
    assert result.rejection.iloc[3] == 'mark_price|mark_iv'
    # Zero trade IV still uses the diffusion floor. Endpoint solutions retain
    # the last half-step, even when an observed premium is out of range.
    bad = trades.iloc[[0]].assign(trade_iv=0., trade_iv_pct=0., price=2., mark_price=2.)
    row = infer_trade_marks(bad).iloc[0]
    assert row.inferred_forward == 106 - 12 / 2**32
    assert row.mark_iv == (1 - (1 - 1e-8) / 2**32) / np.sqrt(4 / 8760)
    assert row.rejection == 'basis|mark_iv|trade_iv'
    zero = infer_trade_marks(bad.assign(price=0., mark_price=0.)).iloc[0]
    assert zero.rejection == 'basis|probability|price|mark_price|mark_iv|trade_iv'


def test_later_changes_preserve_prefix():
    data = sample()
    cut = data.market.index[2]
    first = reconstruct_deribit_history(data)
    trades, market = data.trades.copy(), data.market.copy()
    trades.loc[trades.trade_time >= cut, 'mark_price'] = 0.
    market.loc[market.index > cut, ['index_price', 'interest_1h', 'last_price', 'delivery_price']] *= 2
    second = reconstruct_deribit_history(replace(data, trades=trades, market=market))
    for x, y in [(first.chain_ts, second.chain_ts), (first.provenance, second.provenance)]:
        assert not x.equals(y)
        pd.testing.assert_frame_equal(x[x.exchange_time <= cut], y[y.exchange_time <= cut], check_exact=True)
    pd.testing.assert_frame_equal(first.spot_data.loc[:cut], second.spot_data.loc[:cut], check_exact=True)


def test_stale_print_remains_valid_without_a_cap():
    data = sample(lookback=pd.Timedelta(hours=36))
    old = data.trades.iloc[[1]]
    result = reconstruct_deribit_history(replace(data, trades=old))
    assert result.provenance.age_hr.tolist() == [36., 37., 38., 39.] * 2


def test_no_future_fill_or_ambiguous_sources():
    data = sample()
    with pytest.raises(ValueError, match='No prior valid observation'):
        reconstruct_deribit_history(replace(data, trades=data.trades.iloc[[0]]))
    with pytest.raises(ValueError, match='No prior valid observation'):
        reconstruct_deribit_history(replace(data, trades=data.trades.assign(mark_price=0.)))
    with pytest.raises(ValueError, match='Ambiguous'):
        reconstruct_deribit_history(replace(data, trades=data.trades.assign(trade_seq=1)))
    with pytest.raises(ValueError, match='pre-expiry'):
        infer_trade_marks(data.trades.assign(trade_time=data.trades.expiry))
    with pytest.raises(ValueError, match='policy'):
        reconstruct_deribit_history(data, policy='other')


def test_explicit_windows_and_roll_override():
    data = sample()
    clock = data.market.index
    other = data.candidates.assign(entry=clock[2], forward_source=clock[1], forward_price=102.)
    pairs = pd.concat([data.candidates, other], ignore_index=True)
    trades = pd.concat([data.trades, data.trades.assign(entry=clock[2])], ignore_index=True)
    combined = replace(data, candidates=pairs, trades=trades)
    with pytest.raises(ValueError, match='Overlapping'):
        reconstruct_deribit_history(combined)
    with pytest.raises(ValueError, match='exclusive end'):
        reconstruct_deribit_history(combined, active_until=clock[[0, 4]])
    result = reconstruct_deribit_history(combined, active_until=clock[[2, 4]])
    assert result.provenance.entry_override.tolist() == [True, False, True, False] * 2
    assert result.chain_ts.forward_price.iloc[2] == 102.
    assert result.provenance.forward_source.iloc[2] == clock[1]
    assert result.provenance.source_time.iloc[2] == clock[0]


def test_simultaneous_strikes_keep_separate_sources():
    first, second = sample(), sample(strike_number=1)
    pairs = pd.concat([first.candidates, second.candidates], ignore_index=True)
    other = second.trades.iloc[[1]].assign(trade_seq=29)
    trades = pd.concat([first.trades, other], ignore_index=True)
    result = reconstruct_deribit_history(replace(first, candidates=pairs, trades=trades))
    assert len(result.chain_ts) == 16
    for strike, sequence in [(100, [11, 12, 12, 14]), (101, [29] * 4)]:
        trace = result.provenance[result.chain_ts.strike.eq(strike)]
        assert trace.trade_seq.tolist() == sequence * 2
