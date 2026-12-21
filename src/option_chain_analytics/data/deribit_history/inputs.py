"""Validate inverse option observations without selecting, pricing or dropping trades."""

from dataclasses import dataclass

import numpy as np
import pandas as pd

_MONTHS = 'JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC'.split()
_PAIR = ['entry', 'expiry', 'strike']
_CANDIDATE = [*_PAIR, 'call', 'put', 'forward_price', 'forward_source']
_TRADE = [*_PAIR, 'contract', 'trade_time', 'trade_seq', 'price', 'mark_price', 'index_price', 'amount', 'trade_iv_pct']
_MARKET = ['index_price', 'interest_1h', 'last_price', 'perp_mark_price']
_OPTIONAL = ('prev_index_price', 'interest_8h', 'delivery_price')


@dataclass(frozen=True, eq=False)
class HistoryInputs:
    """Typed input frames for one inverse currency, in supplied row order.

    The pair key is (entry, expiry, strike) within a ticker. A trade belongs to
    (entry, contract, trade_seq). The entry distinguishes overlapping requests
    for the same instrument. The market index is the complete hourly UTC clock.
    """

    ticker: str
    candidates: pd.DataFrame
    trades: pd.DataFrame
    market: pd.DataFrame


def _frame(name: str, data: pd.DataFrame, fields: list[str], optional: tuple[str, ...] = ()) -> pd.DataFrame:
    if not isinstance(data, pd.DataFrame) or data.empty or not data.columns.is_unique:
        raise ValueError(f'{name} must be a nonempty frame with unique columns')
    missing = set(fields).difference(data.columns)
    extra = set(data.columns).difference(fields, optional)
    if missing or extra:
        raise ValueError(f'{name} columns missing {missing}, unexpected {extra}')
    return data.loc[:, fields + [k for k in optional if k in data]].copy()


def _utc(values: pd.Series | pd.Index, field: str) -> pd.DatetimeIndex:
    if not isinstance(values.dtype, pd.DatetimeTZDtype) or values.hasnans:
        raise ValueError(f'{field} must contain complete timezone-aware timestamps')
    return pd.DatetimeIndex(values).tz_convert('UTC').as_unit('ns')


def _numbers(frame: pd.DataFrame, names: list[str], *, nullable: tuple[str, ...] = ()) -> None:
    for name in names:
        column = frame[name]
        if not (pd.api.types.is_float_dtype(column) or pd.api.types.is_integer_dtype(column)):
            raise ValueError(f'{name} must be numeric')
        values = column.to_numpy(dtype=np.float64, na_value=np.nan)
        if np.isinf(values).any() or (name not in nullable and np.isnan(values).any()):
            raise ValueError(f'Invalid or missing {name}')
        frame[name] = values


def _pairs(ticker: str, data: pd.DataFrame, clock: pd.DatetimeIndex) -> pd.DataFrame:
    pairs = _frame('candidates', data, _CANDIDATE)
    for name in ('entry', 'expiry', 'forward_source'):
        pairs[name] = _utc(pairs[name], name)
    _numbers(pairs, ['strike', 'forward_price'])
    if pairs.duplicated(_PAIR).any() or (pairs[['strike', 'forward_price']] <= 0).any().any():
        raise ValueError('Expected unique candidate windows with positive strikes and forwards')
    if (
        not pairs.entry.isin(clock).all()
        or (pairs.expiry <= pairs.entry).any()
        or (pairs.forward_source >= pairs.entry).any()
    ):
        raise ValueError('Require a prior forward, an on-clock entry and a later expiry')
    if pairs[['call', 'put']].isna().any().any():
        raise ValueError('Both contract symbols are required')
    for row in pairs.itertuples(index=False):
        expiry = row.expiry
        code = f'{expiry.day}{_MONTHS[expiry.month - 1]}{expiry.year % 100:02d}'
        symbol = f'{ticker}-{code}-{np.format_float_positional(row.strike, trim="-")}'
        if (row.call, row.put) != (symbol + '-C', symbol + '-P'):
            raise ValueError(f'Call and put symbols must match {symbol}')
    pairs[['call', 'put']] = pairs[['call', 'put']].astype('string')
    if pairs.groupby('call', sort=False).expiry.nunique().gt(1).any():
        raise ValueError('One symbol cannot denote multiple expiries across windows')
    return pairs


def _prints(data: pd.DataFrame, pairs: pd.DataFrame) -> pd.DataFrame:
    prints = _frame('trades', data, _TRADE)
    for name in ('entry', 'expiry', 'trade_time'):
        prints[name] = _utc(prints[name], name)
    seq = prints.trade_seq
    if not pd.api.types.is_integer_dtype(seq) or seq.isna().any() or (seq < 0).any():
        raise ValueError('trade_seq must be a non-negative integer')
    _numbers(prints, ['strike', 'price', 'mark_price', 'index_price', 'amount', 'trade_iv_pct'])
    if (prints[['index_price', 'amount']] <= 0).any().any() or (prints.trade_time >= prints.expiry).any():
        raise ValueError('Require positive index and amount and a pre-expiry print')
    if (prints[['price', 'mark_price', 'trade_iv_pct']] < 0).any().any():
        raise ValueError('Negative premium or volatility')
    if prints.contract.isna().any() or prints.duplicated(['entry', 'contract', 'trade_seq']).any():
        raise ValueError('Missing contract or repeated trade sequence within a contract window')
    if prints.duplicated([*_PAIR, 'trade_time', 'trade_seq']).any():
        raise ValueError('Cross-side trade order is ambiguous at this timestamp')

    # Match by values, never by source row position or pandas index labels.
    ids = pd.MultiIndex.from_frame(pairs[_PAIR]).get_indexer(pd.MultiIndex.from_frame(prints[_PAIR]))
    if (ids < 0).any():
        raise ValueError('A trade has no matching candidate window and strike')
    contract = prints.contract.to_numpy(dtype=object)
    is_call = contract == pairs.call.to_numpy(dtype=object)[ids]
    if not (is_call | (contract == pairs.put.to_numpy(dtype=object)[ids])).all():
        raise ValueError('Trade symbol does not match its candidate window and strike')
    prints['contract'] = prints.contract.astype('string')
    prints['optiontype'] = pd.array(np.where(is_call, 'C', 'P'), dtype='string')
    # Raw volume includes prints with zero marks or outlying reported IVs.
    prints['trade_iv'] = prints.trade_iv_pct * 0.01
    return prints


def read_history_inputs(
    *,
    ticker: str,
    candidates: pd.DataFrame,
    trades: pd.DataFrame,
    market: pd.DataFrame,
    clock: pd.DatetimeIndex,
) -> HistoryInputs:
    """Read typed frames without assuming a particular file format or strategy.

    Parameters
    ----------
    ticker : str
        Inverse settlement currency, BTC or ETH.
    candidates : pandas.DataFrame
        Entry, expiry, USD strike, call and put symbols, dated forward in USD
        and its strictly earlier source time. Times must be timezone-aware.
    trades : pandas.DataFrame
        Candidate key, contract, trade time and sequence, price and exchange
        mark in coin, USD index, amount in underlying units and reported
        annual trade IV in percent. Earlier lookback prints are allowed.
    market : pandas.DataFrame
        Hourly USD index, last perpetual price and nullable observed perpetual
        mark. Realised interest_1h is a signed decimal for the interval ending
        at the index timestamp. Optional previous index, eight-hour rate and
        nullable delivery prices are retained separately from that rate.
    clock : pandas.DatetimeIndex
        Explicit complete hourly grid, including its terminal point.

    Returns
    -------
    HistoryInputs
        Independent frames with UTC nanosecond times and decimal trade_iv
        alongside the original percentage. Missing observed marks stay null.
    """
    if not isinstance(ticker, str) or ticker not in ('BTC', 'ETH'):
        raise ValueError('Expected BTC or ETH')
    if not isinstance(clock, pd.DatetimeIndex):
        raise ValueError('clock must be a timezone-aware DatetimeIndex')
    clock = _utc(clock, 'clock')
    if (
        len(clock) < 2
        or clock[0] != clock[0].floor('h')
        or not (clock[1:] - clock[:-1] == pd.Timedelta(hours=1)).all()
    ):
        raise ValueError('Expected consecutive UTC hours')
    prices = _frame('market', market, _MARKET, _OPTIONAL)
    prices.index = _utc(prices.index, 'market index')
    if not prices.index.equals(clock):
        raise ValueError('Missing, repeated or unordered market hour')
    _numbers(prices, list(prices), nullable=('perp_mark_price', 'delivery_price'))
    if (prices.drop(columns=['interest_1h', 'interest_8h'], errors='ignore') <= 0).any().any():
        raise ValueError('Expected positive market prices')
    pairs = _pairs(ticker, candidates, clock)
    return HistoryInputs(ticker, pairs, _prints(trades, pairs), prices)
