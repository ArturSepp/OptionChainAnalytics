"""Estimate inverse option marks from simulated prints. No files, credentials or network."""

from enum import Enum, auto

import numpy as np
import pandas as pd
from vanilla_option_pricers import compute_bsm_vanilla_price

import option_chain_analytics as oca
from option_chain_analytics.deribit_history import HistoryInputs, read_history_inputs


def simulated_inputs(ticker: str) -> HistoryInputs:
    """Make a four-hour market with one prior print and a second print at entry."""
    clock = pd.date_range('2024-01-02 04:00', periods=5, freq='h', tz='UTC')
    entry, expiry = clock[0], clock[-1]
    simulation = oca.generate_simulated_options_data(
        ticker=ticker, value_times=[entry], expiries=[expiry], spot_prices=[100.],
        strike_multipliers=[1.0, 1.01], rate=0., dividend_yield=0.,
    )
    strike = float(simulation.chain_ts.strike.min())
    key = dict(entry=entry, expiry=expiry, strike=strike)
    stem = f'{ticker}-2JAN24-{strike:g}'
    pair = dict(**key, call=stem + '-C', put=stem + '-P', forward_price=100.,
                forward_source=entry - pd.Timedelta(minutes=1))
    prints = []
    for seq, side, when, vol in [(1, 'P', entry - pd.Timedelta(minutes=5), .55), (2, 'C', entry, .65)]:
        years = (expiry - when) / pd.Timedelta(days=365)
        premium = compute_bsm_vanilla_price(100., strike, years, vol, side) / 100.
        prints.append(dict(**key, contract=stem + '-' + side, trade_time=when, trade_seq=seq,
                           index_price=100., amount=1., price=premium, mark_price=premium, trade_iv_pct=100 * vol))
    market = pd.DataFrame(dict(index_price=[100., 100.2, 99.8, 100.1, 100.3], last_price=100.1,
                               perp_mark_price=[100., np.nan, np.nan, np.nan, 100.2],
                               interest_1h=[0., .0001, 0., -.0001, 0.]), index=clock)
    return read_history_inputs(ticker=ticker, candidates=pd.DataFrame([pair]), trades=pd.DataFrame(prints),
                               market=market, clock=clock)


class Locals(Enum):
    BTC = auto()
    ETH = auto()


def run_local(local: Locals = Locals.BTC) -> None:
    """Display estimated coin premiums and their strictly earlier source prints."""
    history = oca.reconstruct_deribit_history(simulated_inputs(local.name))
    panel = oca.OptionsDataDFs(**history.as_options_data())
    trace = history.provenance
    if not (trace.source_time < trace.exchange_time).all() or trace.trade_seq.tolist() != [1, 2, 2, 2] * 2:
        raise AssertionError('A print at entry must first affect the following hour')
    view = panel.chain_ts.merge(trace, on=['exchange_time', 'contract'], validate='1:1', sort=False)
    print(f'{local.name} simulation, {len(view)} estimated option rows')
    print(view[['exchange_time', 'contract', 'mark_price', 'mark_iv', 'source_time']].to_string(index=False))


if __name__ == '__main__':
    run_local(local=Locals.BTC)
