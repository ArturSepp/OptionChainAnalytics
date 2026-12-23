"""Deterministic offline Deribit responses. Never contact a provider in the test suite."""

from dataclasses import replace
from types import SimpleNamespace
import json

import pandas as pd
import pytest

from option_chain_analytics.data.deribit_history import download as dl
from option_chain_analytics.data.deribit_history.history import HISTORY, PUBLIC, TRADES, CoverageError, HistoryRequest

_PAUSE = dl._pause
START = pd.Timestamp('2024-01-02 05:00', tz='UTC')
MS = START.value // 1_000_000
SYMBOL = 'BTC-2JAN24-100-C'
REQ = HistoryRequest('trades', SYMBOL, START, START + pd.Timedelta(milliseconds=4))


def result(value):
    return 200, {}, json.dumps({'jsonrpc': '2.0', 'result': value}).encode()


def trade(seq, offset=0):
    return dict(instrument_name=SYMBOL, timestamp=MS + offset, trade_id=str(seq), trade_seq=seq,
                price=.02, amount=1., mark_price=.021, index_price=100., iv=60.)


def page(*rows, more=False):
    return result(dict(trades=list(rows), has_more=more))


def responses(*entries):
    queue = iter(entries)

    def transport(host, method, params, timeout):
        transport.calls.append((host, method, params, timeout))
        response = next(queue)
        if isinstance(response, Exception):
            raise response
        return response

    transport.calls = []
    return transport


@pytest.fixture(autouse=True)
def no_http(monkeypatch):
    monkeypatch.setattr(dl, '_get', lambda *args: pytest.fail('HTTP forbidden'))
    monkeypatch.setattr(dl, '_pause', lambda method: None)


def test_split_time_ties_and_offline_replay(tmp_path):
    a, b, c = trade(1, 1), trade(2, 1), trade(3, 3)
    send = responses(page(a, more=True), page(b, a, a), page(c))
    receipt = dl.download_deribit_history(REQ, tmp_path, transport=send)
    assert dl.load_deribit_responses(REQ, tmp_path) == [a, b, c]
    assert dl.download_deribit_history(REQ, tmp_path) == receipt
    assert receipt['rows'] == 3 and len(receipt['pages']) == 3
    assert [(p['start_timestamp'] - MS, p['end_timestamp'] - MS) for _, _, p, _ in send.calls] == [
        (0, 3), (0, 1), (2, 3)]
    for h, m, params, timeout in send.calls:
        assert (h, m, timeout) == (HISTORY, TRADES, (5, 35))
        assert params['count'] == 1000 and params['sorting'] == 'asc'
    for p in receipt['pages']:
        assert p['retrieved_utc'] and len(p['sha256']) == 64 and 'has_more' in p['pagination']


@pytest.mark.parametrize('failure', [
    TimeoutError(), (429, {'Retry-After': '3'}, b''), (503, {}, b''),
    (200, {}, b'{"jsonrpc":"2.0","error":{"code":10028}}'),
])
def test_retry_and_bounded_backoff(failure, tmp_path, monkeypatch):
    waits = []
    monkeypatch.setattr(dl.time, 'sleep', waits.append)
    send = responses(failure, failure, page())
    receipt = dl.download_deribit_history(REQ, tmp_path, transport=send)
    assert receipt['rows'] == 0 and receipt['pages'][0]['attempts'] == 3
    assert waits in ([1, 2], [3, 3])
    send = responses(failure, failure, failure)
    with pytest.raises(dl.ProviderError, match='3 attempts'):
        dl.download_deribit_history(REQ, tmp_path / 'unavailable', transport=send)
    assert len(send.calls) == 3


@pytest.mark.parametrize('response', [
    (400, {}, b''), (301, {}, b''), (429, {'Retry-After': '500'}, b''),
    (200, {}, b'{"jsonrpc":"2.0","error":{"code":-32602}}'), (200, {}, b'not-json'),
])
def test_permanent_errors_have_no_fallback(tmp_path, response):
    send = responses(response)
    with pytest.raises(dl.ProviderError):
        dl.download_deribit_history(REQ, tmp_path, transport=send)
    assert len(send.calls) == 1
    assert not list(tmp_path.rglob('manifest.json'))


@pytest.mark.parametrize('pages', [
    [page(more=True)],
    [page(trade(1), dict(trade(1), amount=2))],
    [page(trade(1, 4))],
    [page(dict(trade(1), instrument_name='ETH-PERPETUAL'))],
    [page(trade(1), more=True), page(trade(1)), page(trade(1))],
    [page(trade(1), more=True), page(), page()],
    [page(trade(1), more=True)] * 3,
    [result({'trades': []})],
])
def test_ambiguous_incomplete_or_repeated_pages_fail_closed(tmp_path, pages):
    with pytest.raises(CoverageError):
        dl.download_deribit_history(REQ, tmp_path, transport=responses(*pages))
    with pytest.raises(dl.ArchiveError):
        dl.load_deribit_responses(REQ, tmp_path)


def test_resume_and_verify_fingerprints(tmp_path):
    half = page(trade(1), more=True)
    with pytest.raises(dl.ProviderError):
        dl.download_deribit_history(REQ, tmp_path, transport=responses(half, page(trade(1)), (400, {}, b'')))
    before = {p: p.stat().st_mtime_ns for p in tmp_path.rglob('*.gz')}
    assert len(before) == 2
    with pytest.raises(dl.ArchiveError):
        dl.load_deribit_responses(REQ, tmp_path)
    send = responses(page(trade(2, 2)))
    saved = dl.download_deribit_history(REQ, tmp_path, transport=send)
    assert len(send.calls) == 1 and saved['rows'] == 2
    assert all(p.stat().st_mtime_ns == t for p, t in before.items())
    other = dl.download_deribit_history(replace(REQ, kind='last_trade'), tmp_path, transport=responses(page(trade(3))))
    assert saved['identity'] != other['identity']
    extra = dl.download_deribit_history(replace(REQ, end=REQ.end + pd.Timedelta(1, 'ms')),
                                        tmp_path, transport=responses(page()))
    assert saved['identity'] != extra['identity']
    next(iter(before)).write_bytes(b'truncated')
    with pytest.raises(dl.ArchiveError):
        dl.download_deribit_history(REQ, tmp_path)


def test_manifest_collision_and_missing_page_do_not_repair(tmp_path):
    saved = dl.download_deribit_history(REQ, tmp_path, transport=responses(page()))
    path = tmp_path / saved['identity'] / 'manifest.json'
    path.write_text('{}')
    with pytest.raises(dl.ArchiveError):
        dl.load_deribit_responses(REQ, tmp_path)


def test_saturated_single_millisecond(tmp_path):
    request = replace(REQ, end=START + pd.Timedelta(milliseconds=1))
    with pytest.raises(CoverageError, match='Saturated'):
        dl.download_deribit_history(request, tmp_path, transport=responses(page(*(trade(i) for i in range(1000)))))


def test_expired_subset_and_truncation(tmp_path):
    req = replace(REQ, kind='catalogue', instrument='BTC', required=(SYMBOL, SYMBOL[:-1] + 'P'))
    rows = [dict(creation_timestamp=MS-100, expiration_timestamp=MS, strike=100., instrument_name=name)
            for name in req.required]
    with pytest.raises(CoverageError, match='Incomplete catalogue'):
        dl.download_deribit_history(req, tmp_path / 'short', transport=responses(result(rows[:1])))
    info = dl.download_deribit_history(req, tmp_path, transport=responses(result(rows)))
    assert info['coverage'] == 'required_symbols'
    assert dl.load_deribit_responses(req, tmp_path) == rows


@pytest.mark.parametrize('kind', ['funding', 'candles', 'future_candles', 'option_candles'])
def test_hourly_coverage_and_bar_end(tmp_path, kind):
    name = {'option_candles': SYMBOL, 'future_candles': 'BTC-2JAN24'}.get(kind, 'BTC-PERPETUAL')
    req = HistoryRequest(kind, name, START, START + pd.Timedelta(hours=1))
    if kind == 'funding':
        row = dict(timestamp=MS, index_price=101., interest_1h=-.001, prev_index_price=100., interest_8h=.01)
        payload = [row]
    else:
        payload = dict(status='ok', ticks=[MS], open=[99.], low=[98.], high=[101.], close=[100.], cost=[1.], volume=[1.])
    send = responses(result(payload))
    dl.download_deribit_history(req, tmp_path, transport=send)
    assert send.calls[0][0] == (HISTORY if kind in ('future_candles', 'option_candles') else PUBLIC)
    values = dl.load_deribit_responses(req, tmp_path)
    if kind == 'funding':
        assert values == payload
    else:
        assert values[0]['close_time'] == MS + 3600000
    with pytest.raises(CoverageError, match='Incomplete hourly'):
        dl.download_deribit_history(replace(req, end=req.end + pd.Timedelta(hours=1)), tmp_path,
                                    transport=responses(result(payload)))


def test_hourly_windows_cover_inclusive_terminal_clock_without_overlap(tmp_path):
    first = pd.Timestamp('2024-05-03 08:00Z')
    stop = pd.Timestamp('2024-11-22 09:00Z')
    windows = HistoryRequest.hourly_windows('funding', 'ETH-PERPETUAL', first, stop)
    assert len(windows) == 8
    assert windows[0].start == first and windows[-1].end == stop
    assert all(a.end == b.start for a, b in zip(windows, windows[1:]))
    assert all(w.end - w.start <= pd.Timedelta(days=28) for w in windows)

    def transport(host, method, params, timeout):
        assert host == PUBLIC and method == 'get_funding_rate_history'
        return result([dict(timestamp=t, index_price=101., prev_index_price=100., interest_1h=0., interest_8h=0.)
                       for t in range(params['start_timestamp'] + 1, params['end_timestamp'] + 1, 3600000)])

    ticks = []
    for req in windows:
        receipt = dl.download_deribit_history(req, tmp_path, transport=transport)
        assert dl.download_deribit_history(req, tmp_path) == receipt
        ticks.extend(row['timestamp'] for row in dl.load_deribit_responses(req, tmp_path))
    assert ticks == list(range(first.value // 1000000, stop.value // 1000000, 3600000))
    assert len(ticks) == 4873


@pytest.mark.parametrize('kind,name', [
    ('option_candles', 'BTC-PERPETUAL'), ('option_candles', 'ETH-3JAN24'),
    ('option_candles', 'BTC-3JAN24-0-C'), ('trades', SYMBOL), ('last_trade', SYMBOL),
])
def test_hourly_windows_reject_wrong_route(kind, name):
    with pytest.raises(ValueError):
        HistoryRequest.hourly_windows(kind, name, START, START + pd.Timedelta(hours=1))


def test_hourly_windows_reject_bad_interval():
    for start in (START.tz_localize(None), START + pd.Timedelta(minutes=1), START + pd.Timedelta(hours=1)):
        with pytest.raises(ValueError):
            HistoryRequest.hourly_windows('candles', 'BTC-PERPETUAL', start, START + pd.Timedelta(hours=1))


def test_option_candle_requires_nonnegative_volume_and_keeps_empty_hours(tmp_path):
    req = HistoryRequest('option_candles', SYMBOL, START, START + pd.Timedelta(hours=1))
    raw = dict(status='ok', ticks=[MS], open=[.02], low=[.02], high=[.02], close=[.02], cost=[0.], volume=[0.])
    dl.download_deribit_history(req, tmp_path, transport=responses(result(raw)))
    row, = dl.load_deribit_responses(req, tmp_path)
    assert row['volume'] == 0 and 'mark_price' not in row
    with pytest.raises(CoverageError):
        dl.download_deribit_history(req, tmp_path / 'bad', transport=responses(result(dict(raw, volume=[-1.]))))


def test_delivery_offsets_and_identity(tmp_path):
    req = HistoryRequest('delivery', 'ETH', START, START + pd.Timedelta(days=2))
    pages = [result(dict(records_total=2, data=[dict(date=f'2024-01-0{i}', delivery_price=123.)])) for i in (3, 2)]
    send = responses(*pages)
    saved = dl.download_deribit_history(req, tmp_path, transport=send)
    assert [call[2]['offset'] for call in send.calls] == [0, 1]
    rows = dl.load_deribit_responses(req, tmp_path)
    assert [row['date'] for row in rows] == ['2024-01-02', '2024-01-03']
    assert [row['available_at'] for row in rows] == [p['retrieved_utc'] for p in reversed(saved['pages'])]
    with pytest.raises(CoverageError):
        dl.download_deribit_history(req, tmp_path / 'repeat', transport=responses(pages[0], pages[0]))


@pytest.mark.parametrize('changes', [
    dict(kind='private'), dict(instrument='../BTC'), dict(start=START.tz_localize(None)),
    dict(end=START), dict(end=START + pd.Timedelta(days=32)), dict(start=START + pd.Timedelta(1, 'ns')),
    dict(kind='catalogue', instrument='ETH'),
])
def test_only_bounded_public_requests(tmp_path, changes):
    with pytest.raises(ValueError):
        dl.download_deribit_history(replace(REQ, **changes), tmp_path)


def test_missing_committed_page_is_never_refetched(tmp_path):
    saved = dl.download_deribit_history(REQ, tmp_path, transport=responses(page()))
    folder = tmp_path / saved['identity'] / saved['pages'][0]['page']
    folder.rename(tmp_path / 'unavailable')
    with pytest.raises(dl.ArchiveError, match='Missing published page'):
        dl.download_deribit_history(REQ, tmp_path)


def test_last_trade_is_one_strictly_prior_print(tmp_path):
    req = replace(REQ, kind='last_trade')
    send = responses(page(trade(33, 3), more=True))
    dl.download_deribit_history(req, tmp_path, transport=send)
    assert len(send.calls) == 1
    assert send.calls[0][2] == dict(instrument_name=SYMBOL, start_timestamp=MS, end_timestamp=MS + 3,
                                    sorting='desc', count=1)
    assert dl.load_deribit_responses(req, tmp_path) == [trade(33, 3)]


def test_throttle_shared_across_methods(monkeypatch):
    waits = []
    clock = SimpleNamespace(monotonic=lambda: 10. + sum(waits), sleep=waits.append)
    monkeypatch.setattr(dl, 'time', clock)
    monkeypatch.setattr(dl, '_NEXT', 0.)
    _PAUSE('get_instruments')
    _PAUSE(TRADES)
    _PAUSE(TRADES)
    assert waits == pytest.approx([0., 1.1, .25])
