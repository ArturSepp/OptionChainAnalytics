"""Bounded Deribit history queries and their deterministic, transport-free parsing."""

import math
import re
from dataclasses import dataclass
from datetime import datetime, timezone

import pandas as pd

HOUR = 3_600_000
TRADES = 'get_last_trades_by_instrument_and_time'
HISTORY = 'history.deribit.com'
PUBLIC = 'www.deribit.com'
ROUTES = {
    'catalogue': (HISTORY, 'get_instruments'),
    'trades': (HISTORY, TRADES),
    'last_trade': (HISTORY, TRADES),
    'candles': (PUBLIC, 'get_tradingview_chart_data'),
    'future_candles': (HISTORY, 'get_tradingview_chart_data'),
    'option_candles': (HISTORY, 'get_tradingview_chart_data'),
    'funding': (PUBLIC, 'get_funding_rate_history'),
    'delivery': (PUBLIC, 'get_delivery_prices'),
}
HOURLY = ('funding', 'candles', 'future_candles', 'option_candles')
INSTRUMENT = re.compile(r'(BTC|ETH)-(PERPETUAL|\d{1,2}[A-Z]{3}\d{2}(?:-\d+(?:d\d+)?-[CP])?)')


class HistoryError(Exception):
    """A history request cannot be completed."""


class CoverageError(HistoryError):
    """The response cannot establish the requested coverage."""


def _require(condition, message):
    if not condition:
        raise CoverageError(message)


def _ms(value):
    stamp = pd.Timestamp(value)
    if pd.isna(stamp) or stamp.tzinfo is None or stamp.value % 1_000_000:
        raise ValueError('Expected an aware timestamp at millisecond resolution')
    return stamp.value // 1_000_000


@dataclass(frozen=True)
class HistoryRequest:
    """One read-only UTC interval [start, end), up to 31 days.

    Use BTC or ETH for delivery or catalogue and a symbol for other routes.
    An expired catalogue is verifiable only for explicitly required instruments.
    Candle times refer to bar opens. Funding times label completed intervals.
    """

    kind: str
    instrument: str
    start: pd.Timestamp
    end: pd.Timestamp
    required: tuple[str, ...] = ()

    @classmethod
    def hourly_windows(cls, kind: str, instrument: str, start: pd.Timestamp,
                       end: pd.Timestamp) -> tuple['HistoryRequest', ...]:
        """Plan consecutive four-week downloads for an explicit half-open hourly range.

        Funding is indexed by the interval end, candles by the interval start.
        For each returned request use download_deribit_history or replay the
        corresponding local archive with load_deribit_responses. Each window
        retains the standard page and exact hourly coverage checks.
        """
        if kind not in HOURLY:
            raise ValueError('Expected an hourly funding or candle route')
        lo, hi = _ms(start), _ms(end)
        if lo >= hi or lo % HOUR or hi % HOUR:
            raise ValueError('Expected increasing UTC hour boundaries')
        step = 28 * 24 * HOUR
        windows = []
        for left in range(lo, hi, step):
            window = cls(kind, instrument, pd.Timestamp(left, unit='ms', tz='UTC'),
                         pd.Timestamp(min(left + step, hi), unit='ms', tz='UTC'))
            window.specification()
            windows.append(window)
        return tuple(windows)

    def specification(self) -> dict:
        start, end = _ms(self.start), _ms(self.end)
        if self.kind not in ROUTES or not 0 < end - start <= 31 * 24 * HOUR:
            raise ValueError('Unsupported method or unbounded interval')
        name = self.instrument
        if self.kind in ('delivery', 'catalogue'):
            if name not in ('BTC', 'ETH'):
                raise ValueError('Expected BTC or ETH')
        elif not INSTRUMENT.fullmatch(name):
            raise ValueError('Expected an inverse instrument')
        if self.kind == 'catalogue':
            if not self.required or any(not INSTRUMENT.fullmatch(k) or not k.startswith(name + '-')
                                        or not k.endswith(('-C', '-P')) for k in self.required):
                raise ValueError('Specify the expected expired option names')
        elif self.required:
            raise ValueError('Only the catalogue accepts required names')
        if (self.kind in HOURLY or self.kind == 'delivery') and (start % HOUR or end % HOUR):
            raise ValueError('Hourly requests must be aligned')
        if self.kind in ('funding', 'candles') and not name.endswith('-PERPETUAL'):
            raise ValueError('Expected a perpetual')
        if self.kind == 'future_candles' and (name.count('-') != 1 or name.endswith('-PERPETUAL')):
            raise ValueError('Expected a dated future')
        if self.kind == 'option_candles':
            if not name.endswith(('-C', '-P')) or float(name.split('-')[2].replace('d', '.')) <= 0:
                raise ValueError('Expected an inverse option with a positive strike')
        host, method = ROUTES[self.kind]
        return dict(version=1, host=host, method=method, kind=self.kind, instrument=name,
                    start_ms=start, end_exclusive_ms=end, required=sorted(set(self.required)))


def _number(x):
    return type(x) in (int, float) and math.isfinite(x)


def _integer(x):
    return type(x) is int and x >= 0


def _trades(spec, page):
    name = spec['instrument']
    latest = spec['kind'] == 'last_trade'
    seen, confirmed = {}, set()

    def window(lo, hi):
        params = dict(instrument_name=name, start_timestamp=lo, end_timestamp=hi - 1,
                      count=1 if latest else 1000, sorting='desc' if latest else 'asc')
        block = page(params)
        rows, more = block['trades'], block['has_more']
        _require(type(more) is bool and isinstance(rows, list) and len(rows) <= params['count'], 'Bad trade page')
        _require(rows or not more, 'Empty nonterminal page')
        for row in rows:
            ts = row['timestamp']
            _require(row['instrument_name'] == name and _integer(ts) and lo <= ts < hi, 'Repeated or off-range page')
            _require(isinstance(row['trade_id'], str) and row['trade_id'] and _integer(row['trade_seq']),
                     'Invalid trade identity')
            fields = ['index_price', 'price', 'amount', 'mark_price']
            if name.endswith(('-C', '-P')):
                fields.append('iv')
            _require(all(_number(row[k]) and row[k] >= 0 for k in fields)
                     and row['index_price'] > 0 and row['amount'] > 0, 'Invalid trade values')
            key = (name, row['trade_id'])
            _require(seen.setdefault(key, row) == row, 'Conflicting trade ID')
        if not latest and (more or len(rows) == params['count']):
            # Split time, never advance past the last print of a partial millisecond.
            _require(hi - lo > 1, 'Saturated millisecond')
            mid = (lo + hi) // 2
            window(lo, mid)
            window(mid, hi)
        else:
            confirmed.update((name, row['trade_id']) for row in rows)

    window(spec['start_ms'], spec['end_exclusive_ms'])
    _require(confirmed == set(seen), 'A trade disappeared during pagination')
    result = sorted(seen.values(), key=lambda r: (r['timestamp'], r['trade_seq']))
    _require(len({r['trade_seq'] for r in result}) == len(result), 'Ambiguous trade sequence')
    return result


def _catalogue(spec, page):
    currency = spec['instrument']
    raw = page(dict(currency=currency, kind='option', expired='true'))
    _require(isinstance(raw, list), 'Unexpected catalogue response')
    found = {}
    for row in raw:
        expiry = row['expiration_timestamp']
        _require(_integer(expiry), 'Missing expiry')
        if not spec['start_ms'] <= expiry < spec['end_exclusive_ms']:
            continue
        name = row['instrument_name']
        _require(name.startswith(currency + '-') and name.endswith(('-C', '-P'))
                 and _integer(row['creation_timestamp']) and row['creation_timestamp'] < expiry
                 and _number(row['strike']) and row['strike'] > 0, 'Invalid catalogue instrument')
        _require(name not in found, 'Duplicate catalogue instrument')
        found[name] = row
    missing = set(spec['required']).difference(found)
    _require(not missing, f'Incomplete catalogue, missing {sorted(missing)}')
    return list(found.values())


def _hourly(spec, page):
    lo, hi = spec['start_ms'], spec['end_exclusive_ms']
    rows = []
    for start in range(lo, hi, 500 * HOUR):
        stop = min(hi, start + 500 * HOUR)
        params = dict(instrument_name=spec['instrument'], start_timestamp=start, end_timestamp=stop - 1)
        if spec['kind'] == 'funding':
            # The funding endpoint can exclude the start and include the end.
            params.update(start_timestamp=start - 1, end_timestamp=stop - 1)
            block = page(params)
            _require(isinstance(block, list), 'Invalid funding response')
            for r in block:
                _require(all(_number(r[k]) for k in ('index_price', 'interest_1h', 'interest_8h', 'prev_index_price'))
                         and r['index_price'] > 0 and r['prev_index_price'] > 0, 'Invalid funding fields')
        else:
            raw = page(dict(params, resolution='60'))
            _require(raw['status'] == 'ok', 'No hourly candles')
            fields = ('ticks', 'open', 'high', 'low', 'close', 'volume', 'cost')
            block = [dict(zip(fields, values)) for values in zip(*(raw[k] for k in fields), strict=True)]
            for r in block:
                _require(all(_number(v) for v in r.values()) and r['close'] > 0, 'Invalid candle')
                if spec['kind'] == 'option_candles':
                    _require(r['volume'] >= 0 and r['cost'] >= 0, 'Invalid option candle volume or cost')
                r['timestamp'] = r['ticks']
                r['close_time'] = r['ticks'] + HOUR
        _require(all(_integer(r['timestamp']) for r in block), 'Invalid timestamp')
        block.sort(key=lambda r: r['timestamp'])
        _require([r['timestamp'] for r in block] == list(range(start, stop, HOUR)), 'Incomplete hourly coverage')
        rows.extend(block)
    return rows


def _date(ms):
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).date().isoformat()


def _delivery(spec, page):
    first, last = spec['start_ms'], spec['end_exclusive_ms'] - 1
    rows, dates, total = [], set(), None
    while total is None or len(rows) < total:
        data = page(dict(index_name=spec['instrument'].lower() + '_usd', offset=len(rows), count=100,
                         start_timestamp=first, end_timestamp=last))
        block = data['data']
        if total is None:
            total = data['records_total']
        _require(_integer(total) and total <= 32 and data['records_total'] == total
                 and isinstance(block, list) and len(rows) + len(block) <= total
                 and (block or not total), 'Invalid delivery pagination')
        for row in block:
            day = row['date']
            _require(_date(first) <= day <= _date(last) and day not in dates
                     and _number(row['delivery_price']) and row['delivery_price'] > 0, 'Invalid delivery row')
            dates.add(day)
            rows.append(row)
    return sorted(rows, key=lambda r: r['date'])


def collect(spec: dict, page) -> list[dict]:
    """Validate complete pages from the caller. No implicit transport."""
    kind = spec['kind']
    parser = {'trades': _trades, 'last_trade': _trades, 'catalogue': _catalogue, 'delivery': _delivery}
    try:
        return parser.get(kind, _hourly)(spec, page)
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        raise CoverageError(f'Invalid {kind} response: {exc}') from exc
