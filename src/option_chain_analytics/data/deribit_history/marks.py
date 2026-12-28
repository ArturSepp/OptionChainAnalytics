"""Offline estimates for explicitly requested inverse call/put windows."""

from dataclasses import dataclass

import numpy as np
import pandas as pd
from numba import njit
from scipy.special import ndtr
from vanilla_option_pricers import (
    compute_bsm_vanilla_delta_vector,
    compute_bsm_vanilla_price,
    compute_bsm_vanilla_price_vector,
)

from option_chain_analytics.data.cache import _coerce_oca_options_frame
from option_chain_analytics.option_chain import SliceColumn

from .inputs import HistoryInputs, _PAIR, _utc

POLICY = 'inverse_prior_print_v1'
_YEAR = pd.Timedelta(days=365)


@dataclass(frozen=True, eq=False)
class DeribitHistory:
    """Estimated option panel, observed market clock and per-leg source information."""

    chain_ts: pd.DataFrame
    spot_data: pd.DataFrame
    ticker: str
    provenance: pd.DataFrame
    manifest: dict

    def as_options_data(self) -> dict:
        """Return just the three constructor arguments for OptionsDataDFs."""
        return dict(chain_ts=self.chain_ts, spot_data=self.spot_data, ticker=self.ticker)


# infer_bsm_implied_vol does not implement the two fixed 31-step brackets or
# their endpoint midpoints. Use VOP valuation with one year and total volatility.
@njit
def _invert(index, strike, side, premium, mark, std):
    forward = np.empty_like(index)
    mark_std = np.empty_like(index)
    for i in range(len(index)):
        right = 'C' if side[i] == 1 else 'P'
        lo, hi = 0.94 * index[i], 1.06 * index[i]
        for _ in range(31):
            f = (lo + hi) / 2
            value = compute_bsm_vanilla_price(f, strike[i], 1.0, std[i], right) / f
            if side[i] * (value - premium[i]) < 0:
                lo = f
            else:
                hi = f
        f = forward[i] = (lo + hi) / 2
        lo, hi = 1e-8, 1.0
        for _ in range(31):
            s = (lo + hi) / 2
            if compute_bsm_vanilla_price(f, strike[i], 1.0, s, right) / f < mark[i]:
                lo = s
            else:
                hi = s
        mark_std[i] = (lo + hi) / 2
    return forward, mark_std


def infer_trade_marks(trades: pd.DataFrame) -> pd.DataFrame:
    """Annotate every normalised print in input order, including rejected trades.

    Trade IV locates the dated forward. The separate coin mark determines
    annual decimal mark IV. Rejection reasons list all failed checks.
    """
    years = ((trades.expiry - trades.trade_time) / _YEAR).to_numpy()
    if not (years > 0).all():
        raise ValueError('Expected strictly pre-expiry trades')
    index, strike, price, mark, raw_iv = trades[
        ['index_price', 'strike', 'price', 'mark_price', 'trade_iv_pct']
    ].to_numpy(dtype=float).T
    side = np.where(trades.optiontype == 'C', 1, -1)
    root_t = np.sqrt(years)
    std = np.maximum(trades.trade_iv.to_numpy() * root_t, 1e-9)
    forward, mark_std = _invert(index, strike, side, price, mark, std)
    iv = mark_std / root_t
    basis = forward / index - 1
    prob = ndtr(side * (np.log(forward / strike) / std - std / 2))
    reasons = np.full(len(trades), '', dtype=object)
    for name, valid in (
        ('basis', np.abs(basis) < 0.03),
        ('probability', prob > 0.003),
        ('price', price > 0),
        ('mark_price', mark > 0),
        ('mark_iv', (iv >= 0.015) & (iv <= 5)),
        ('trade_iv', (raw_iv >= 1) & (raw_iv <= 500)),
    ):
        reasons[~valid] += name + '|'
    return trades.assign(
        inferred_forward=forward, basis=basis, mark_iv=iv, probability=prob,
        eligible=reasons == '', rejection=pd.Series(reasons, dtype='string').str.rstrip('|').array,
    )


def _prior_prints(inputs: HistoryInputs, until: pd.DatetimeIndex | None) -> pd.DataFrame:
    pairs = inputs.candidates.reset_index(drop=True)
    clock = inputs.market.index
    ends = pd.DatetimeIndex(pairs.expiry) if until is None else _utc(until, 'active_until')
    if len(ends) != len(pairs) or (ends > pairs.expiry).any() or (ends <= pairs.entry).any():
        raise ValueError('Require one exclusive end after entry and at or before expiry per pair')
    starts = clock.searchsorted(pairs.entry)
    stops = clock.searchsorted(ends)
    hours = np.concatenate([np.arange(i, j) for i, j in zip(starts, stops)])
    ticks = pairs.iloc[np.repeat(pairs.index, stops - starts)].copy()
    ticks['pair'] = ticks.index
    ticks['exchange_time'] = clock.take(hours)
    ticks['spot_price'] = inputs.market.index_price.to_numpy()[hours]
    ticks = ticks.sort_values('exchange_time', kind='stable')
    if ticks.duplicated(['exchange_time', 'call']).any():
        raise ValueError('Overlapping windows for the same contract')

    tape = infer_trade_marks(inputs.trades)
    tape['pair'] = pd.MultiIndex.from_frame(pairs[_PAIR]).get_indexer(pd.MultiIndex.from_frame(tape[_PAIR]))
    if (tape.pair < 0).any():
        raise ValueError('Unmatched trade window')
    if tape.duplicated(['pair', 'trade_time', 'trade_seq']).any():
        raise ValueError('Ambiguous trade order')
    sources = tape.loc[tape.eligible, ['pair', 'trade_time', 'trade_seq', 'optiontype', 'basis', 'mark_iv']]
    sources = sources.sort_values(['trade_time', 'trade_seq'])
    prior = pd.merge_asof(
        ticks, sources, by='pair', left_on='exchange_time', right_on='trade_time', allow_exact_matches=False,
    )
    missing = ~(prior.trade_time < prior.exchange_time)
    if missing.any():
        row = prior[missing].iloc[0]
        raise ValueError(f'No prior valid observation for {row.call} / {row.put} at {row.exchange_time}')
    return prior


def _legs(rows: pd.DataFrame, ticker: str, policy: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Build both legs with one coin per contract and premium in coins.

    At each observation the premium is the USD Black price divided by F,
    the expiry forward in USD per coin. Time to maturity is in ACT/365 years.
    """
    if ticker not in ('BTC', 'ETH'):
        raise ValueError(f'Expected BTC or ETH, got {ticker!r}')
    time = rows.exchange_time
    remaining = rows.expiry - time
    ttm = (remaining / _YEAR).to_numpy()
    at_entry = time == rows.entry
    decay = remaining / (rows.expiry - rows.trade_time)
    dated = rows.spot_price * (1 + rows.basis * decay)
    f = dated.where(~at_entry, rows.forward_price).to_numpy()
    k, iv = rows.strike.to_numpy(), rows.mark_iv.to_numpy()
    trace = pd.DataFrame(dict(
        ticker=ticker, exchange_time=time, estimated=True, source_time=rows.trade_time,
        source_side=np.where(rows.optiontype == 'C', 1, -1), trade_seq=rows.trade_seq,
        age_hr=(time - rows.trade_time) / pd.Timedelta(hours=1), source_basis=rows.basis,
        forward_basis=f / rows.spot_price - 1, entry_override=at_entry,
        forward_source=rows.trade_time.where(~at_entry, rows.forward_source), policy=policy,
    ))
    common = pd.DataFrame(dict(
        exchange_time=time, expiry=rows.expiry, strike=k, ttm=ttm, mat_id=rows.expiry.dt.strftime('%d%b%Y'),
        underlying_index=rows.call.str.rsplit('-', n=2).str[0], spot_price=rows.spot_price,
        forward_price=f, usd_multiplier=f, discount=1.0, mark_iv=iv,
        # Each option represents one coin. The BTC order increment is 0.1 BTC.
        contract_size=1.0,
    ))
    legs, provenance = [], []
    for right, symbol in (('C', rows.call), ('P', rows.put)):
        premium = compute_bsm_vanilla_price_vector(f, k, ttm, iv, right, 1.0) / f
        delta = compute_bsm_vanilla_delta_vector(ttm, f, k, iv, right, 1.0)
        legs.append(common.assign(contract=symbol, optiontype=right, mark_price=np.maximum(premium, 0), delta=delta))
        provenance.append(trace.assign(contract=symbol))
    chain = pd.concat(legs, ignore_index=True).reindex(columns=[c.value for c in SliceColumn])
    return _coerce_oca_options_frame(chain), pd.concat(provenance, ignore_index=True)


def reconstruct_deribit_history(
    inputs: HistoryInputs, *, active_until: pd.DatetimeIndex | None = None, policy: str = POLICY,
) -> DeribitHistory:
    """Estimate both legs from the latest eligible print of either side strictly before each hour.

    Supply validated inputs for the requested pairs. Each window starts at
    entry and ends exclusively at expiry or the corresponding active_until
    timestamp (in candidate order). The market clock bounds all windows and
    retains the settlement observation. No age cap or future fill is applied.
    The valuation time labels an estimate, not an observed trade or quote.

    Parameters
    ----------
    inputs : HistoryInputs
        Validated candidate pairs, trades and market data.
    active_until : pandas.DatetimeIndex, optional
        Exclusive cutoffs in candidate order.
    policy : str
        Reconstruction rule, restricted to inverse_prior_print_v1.

    Returns
    -------
    DeribitHistory
        Estimated inverse option marks in coin, hourly market data, provenance and manifest.
    """
    if policy != POLICY:
        raise ValueError(f'Unsupported reconstruction policy {policy}')
    prior = _prior_prints(inputs, active_until)
    chain, provenance = _legs(prior, inputs.ticker, policy)
    market = inputs.market
    spot = market.assign(
        close=market.index_price, mark_price=market.perp_mark_price.fillna(market.last_price),
        perp_observed=market.perp_mark_price.notna(), funding_proxy=False, source='Deribit interest_1h',
    )
    manifest = dict(policy=policy, ticker=inputs.ticker, day_count='ACT/365', bisections=31,
                    pairs=len(inputs.candidates), market_hours=len(market), option_rows=len(chain))
    return DeribitHistory(chain, spot, inputs.ticker, provenance, manifest)
