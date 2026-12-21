"""Local-only history generations, based on the D2 simulated option fixture."""

import json
import os
from pathlib import Path

import pandas as pd
import pytest

from option_chain_analytics import OptionsDataDFs, create_chain_at_time
from option_chain_analytics.data.cache import NORMALIZED_OPTIONS_CACHE_FORMAT, _get_oca_options_arrow_schema
from option_chain_analytics.data.deribit_history import cache
from option_chain_analytics.data.deribit_history.marks import reconstruct_deribit_history
from option_chain_analytics.option_chain import SliceColumn
from test_deribit_history_marks import sample

pq = pytest.importorskip('pyarrow.parquet')


@pytest.fixture
def raw(tmp_path, monkeypatch):
    root = tmp_path / 'raw'
    root.mkdir()
    monkeypatch.setenv('OCA_DATA_PATH', str(root))
    monkeypatch.setenv('OCA_CACHE_PATH', str(tmp_path / 'cache'))
    return root


def build(raw, ticker='BTC', *, until=None):
    data = sample(ticker)
    files = {}
    for part in ('candidates', 'trades', 'market'):
        path = raw / f'{ticker}-{part}.feather'
        if not path.exists():
            getattr(data, part).reset_index(drop=part != 'market').to_feather(path)
        files[part] = path.name
    saved = cache.build_deribit_history_cache(data, sources=files, active_until=until)
    return data, saved


def active(saved):
    return saved.parents[1] / 'manifest.json'


@pytest.mark.parametrize('ticker', ['BTC', 'ETH'])
def test_complete_round_trip_and_schema(raw, ticker):
    data, saved = build(raw, ticker)
    expected = reconstruct_deribit_history(data)
    result = cache.load_local_deribit_history(ticker)
    assert saved.is_relative_to(raw.parent / 'cache' / 'deribit_history' / ticker)
    assert not list(raw.glob('*.parquet'))
    assert result.ticker == ticker and result.manifest == json.loads(active(saved).read_bytes())
    header = result.manifest['header']
    assert header['reconstruction'] == expected.manifest
    assert header['settings']['solver']['steps'] == 31
    assert header['settings']['options_schema'] == '3'
    assert header['settings']['clock']['timezone'] == 'UTC'
    assert header['coverage']['contracts'] == sorted(data.trades.contract.unique())
    assert header['coverage']['start'] == data.market.index[0].isoformat()
    assert header['coverage']['end'] == data.market.index[-1].isoformat()
    assert set(header['sources']) == {'trades', 'market', 'candidates'}
    assert all(len(v['sha256']) == 64 for v in header['sources'].values())
    assert set(result.manifest['files']) == {'options', 'market', 'provenance'}
    schema = pq.read_schema(saved.parent / 'options.parquet')
    assert schema.remove_metadata() == _get_oca_options_arrow_schema()
    assert schema.metadata[b'oca_cache_format'].decode() == NORMALIZED_OPTIONS_CACHE_FORMAT
    assert schema.metadata[b'oca_cache_schema_version'] == b'3'
    assert list(result.chain_ts) == [field.value for field in SliceColumn]
    for name in ('chain_ts', 'spot_data', 'provenance'):
        pd.testing.assert_frame_equal(getattr(result, name), getattr(expected, name), check_exact=True)
    assert result.provenance.source_time.iloc[0] == data.market.index[0] - pd.Timedelta(milliseconds=1)
    assert result.spot_data.index[-1] > result.chain_ts.exchange_time.max()


def test_bounds_lookback_and_exact_or_previous_queries(raw):
    data, saved = build(raw)
    first, second, third, _, expiry = data.market.index
    contract = data.candidates.call.iloc[0]
    requested = second + pd.Timedelta(minutes=30)
    view = cache.load_local_deribit_history(
        'BTC', generation=saved.parent.name, start=requested.tz_convert('Europe/Zurich'),
        end=third, lookback=pd.Timedelta(minutes=30), contracts=[contract],
    )
    for frame in (view.chain_ts, view.provenance):
        assert frame.exchange_time.tolist() == [second, third]
        assert frame.contract.tolist() == [contract, contract]
    assert view.provenance.source_time.tolist() == [first, first]
    assert view.spot_data.index.tolist() == [second, third]
    obj = OptionsDataDFs(**view.as_options_data())
    assert create_chain_at_time(obj, requested) is None
    assert create_chain_at_time(obj, third).value_time == third
    assert create_chain_at_time(obj, requested, time_selection='previous').value_time == second
    assert create_chain_at_time(obj, first, time_selection='previous') is None
    no_prior = cache.load_local_deribit_history('BTC', start=requested, end=third)
    assert no_prior.chain_ts.exchange_time.tolist() == [third, third]
    off_tick = cache.load_local_deribit_history('BTC', start=second + pd.Timedelta(1, unit='ns'), end=third)
    assert off_tick.chain_ts.exchange_time.tolist() == [third, third]
    ns = pd.Timedelta(1, unit='ns')
    between = cache.load_local_deribit_history('BTC', start=second + ns, end=third - ns)
    assert between.chain_ts.empty and between.provenance.empty and between.spot_data.empty
    aligned = cache.load_local_deribit_history('BTC', start=second + ns, lookback=ns, end=third - ns)
    assert aligned.chain_ts.exchange_time.tolist() == [second, second]
    terminal = cache.load_local_deribit_history('BTC', start=expiry, end=expiry)
    assert terminal.chain_ts.empty and terminal.provenance.empty
    assert terminal.spot_data.index.tolist() == [expiry]


def test_old_generation_remains_pinnable_after_window_change(raw):
    data, saved = build(raw)
    until = data.market.index[[2]]
    _, current = build(raw, until=until)
    assert current.parent != saved.parent
    assert current.read_bytes() == active(saved).read_bytes()
    latest = cache.load_local_deribit_history('BTC')
    previous = cache.load_local_deribit_history('BTC', generation=saved.parent.name)
    assert latest.manifest['header']['coverage']['windows'][0]['end'] == until[0].isoformat()
    assert len(previous.chain_ts) == 8 and len(latest.chain_ts) == 4
    assert len(latest.spot_data) == 5


@pytest.mark.parametrize('part', ['trades', 'market', 'candidates'])
def test_same_size_and_timestamp_cannot_hide_changed_raw_source(raw, part):
    _, saved = build(raw)
    before = active(saved).read_bytes()
    path = raw / f'BTC-{part}.feather'
    stat = path.stat()
    changed = bytearray(path.read_bytes())
    changed[5] ^= 1
    path.write_bytes(changed)
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns))
    with pytest.raises(ValueError, match='Stale raw'):
        cache.load_local_deribit_history('BTC')
    assert active(saved).read_bytes() == before


@pytest.mark.parametrize('key', ['policy', 'version', 'clock', 'solver', 'units'])
def test_manifest_must_match_runtime_policy(raw, key):
    _, saved = build(raw)
    doc = json.loads(saved.read_bytes())
    settings = doc['header']['settings']
    if isinstance(settings[key], dict):
        settings[key][next(iter(settings[key]))] = 'changed'
    else:
        settings[key] = 'changed'
    for path in (active(saved), saved):
        path.write_text(json.dumps(doc))
    with pytest.raises(ValueError, match='Incompatible'):
        cache.load_local_deribit_history('BTC')


def test_headers_bound_to_files_even_when_manifests_agree(raw):
    _, saved = build(raw)
    doc = json.loads(saved.read_bytes())
    doc['header']['coverage']['windows'][0]['end'] = doc['header']['coverage']['start']
    for path in (active(saved), saved):
        path.write_text(json.dumps(doc))
    with pytest.raises(ValueError, match='metadata'):
        cache.load_local_deribit_history('BTC')


@pytest.mark.parametrize('part', ['options', 'market', 'provenance'])
def test_reject_mixed_generations_and_missing_components(raw, part):
    _, previous = build(raw)
    _, saved = build(raw)
    path = saved.parent / f'{part}.parquet'
    path.write_bytes((previous.parent / path.name).read_bytes())
    with pytest.raises(ValueError, match='file hash'):
        cache.load_local_deribit_history('BTC', start=sample().market.index[-1])
    path.unlink()
    with pytest.raises(FileNotFoundError):
        cache.load_local_deribit_history('BTC')
    assert not path.exists()


@pytest.mark.parametrize('step', ['writer', 'verification', 'publish'])
def test_interruption_preserves_last_complete_publication(raw, monkeypatch, step):
    data, saved = build(raw)
    prior = active(saved).read_bytes()
    original_write, original_replace = pq.write_table, Path.replace

    def interrupt_write(table, path, **kwargs):
        original_write(table, path, **kwargs)
        if path.name == 'market.parquet':
            if step == 'writer':
                raise OSError('simulated interruption')
            if step == 'verification':
                path.write_bytes(b'incomplete')

    def interrupt_publish(path, target):
        if target == active(saved):
            raise OSError('simulated interruption')
        return original_replace(path, target)

    monkeypatch.setattr(pq, 'write_table', interrupt_write)
    monkeypatch.setattr(Path, 'replace', interrupt_publish)
    with pytest.raises((OSError, ValueError), match='simulated interruption|Parquet'):
        build(raw, until=data.market.index[[2]])
    assert active(saved).read_bytes() == prior
    assert set(saved.parents[1].iterdir()) == {saved.parent, active(saved)}
    assert len(cache.load_local_deribit_history('BTC').chain_ts) == 8


def test_invalid_filters_and_unpublished_cache(raw):
    with pytest.raises(FileNotFoundError):
        cache.load_local_deribit_history('BTC')
    assert not (raw.parent / 'cache').exists()
    data, saved = build(raw)
    clock = data.market.index
    for bad in (dict(start=pd.Timestamp('2024-01-01')), dict(start=clock[1], end=clock[0]),
                dict(start=clock[1], lookback=pd.Timedelta(hours=-1)), dict(lookback=pd.Timedelta(hours=1)),
                dict(contracts=['unknown']), dict(contracts=[]), dict(policy='unknown'), dict(generation='../BTC')):
        with pytest.raises(ValueError):
            cache.load_local_deribit_history('BTC', **bad)
    with pytest.raises(ValueError, match='BTC or ETH'):
        cache.load_local_deribit_history('../BTC')
    with pytest.raises(ValueError, match='OCA_DATA_PATH'):
        cache.build_deribit_history_cache(data, sources={'outside': saved})
    active(saved).write_text('{}')
    with pytest.raises(ValueError, match='manifest'):
        cache.load_local_deribit_history('BTC')
