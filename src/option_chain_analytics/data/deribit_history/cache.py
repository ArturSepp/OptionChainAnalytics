"""Verified offline Parquet generations for inverse option estimates and their sources."""

import hashlib
import json
from collections.abc import Mapping, Sequence
from contextlib import ExitStack
from pathlib import Path
from uuid import UUID, uuid4

import pandas as pd

from option_chain_analytics import local_path
from option_chain_analytics.data.cache import (
    NORMALIZED_OPTIONS_CACHE_FORMAT,
    NORMALIZED_OPTIONS_CACHE_SCHEMA_VERSION,
    NORMALIZED_OPTIONS_DTYPE_POLICY,
    _coerce_oca_options_frame,
    _get_oca_options_arrow_schema,
    _to_oca_options_arrow_table,
)

from .inputs import HistoryInputs
from .marks import POLICY, DeribitHistory, reconstruct_deribit_history

_PARTS = ('options', 'market', 'provenance')
_MANIFEST = 'manifest.json'
_FORMAT = 'option_chain_analytics.deribit_history'
_SCHEMA = 1


def _root(ticker: str) -> Path:
    if ticker not in ('BTC', 'ETH'):
        raise ValueError('Expected BTC or ETH')
    return Path(local_path.get_cache_path()) / 'deribit_history' / ticker


def _settings(policy: str) -> dict:
    """Record the reconstruction policy and units, including coins per option."""
    if policy != POLICY:
        raise ValueError(f'Unsupported reconstruction policy {policy}')
    return dict(
        format=_FORMAT, version=_SCHEMA, options_schema=NORMALIZED_OPTIONS_CACHE_SCHEMA_VERSION,
        dtype_policy=NORMALIZED_OPTIONS_DTYPE_POLICY, policy=policy,
        clock=dict(timezone='UTC', resolution='ns', frequency='1h', bounds='[entry,end)',
                   source='strictly_prior_time_then_sequence', settlement='market_only_at_expiry'),
        units=dict(price='coin', index='USD', forward='USD', multiplier='forward', discount=1,
                   contract_size={'BTC': 1.0, 'ETH': 1.0}, time='ACT/365', age='hours',
                   trade_iv_pct='percent', mark_iv='decimal', interest_1h='decimal_interval_ending'),
        solver=dict(pricer='vanilla-option-pricers', steps=31, forward_over_index=[0.94, 1.06],
                    mark_std=[1e-8, 1.0], trade_std_floor=1e-9, result='midpoint'),
    )


def _digest(path: Path) -> str:
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def _sources(sources: Mapping[str, str | Path]) -> dict:
    root = Path(local_path.get_resource_path()).resolve()
    if not sources:
        raise ValueError('Raw sources are required')
    result = {}
    for role, value in sources.items():
        path = (root / value).resolve()
        if not isinstance(role, str) or not role or not path.is_relative_to(root):
            raise ValueError('Expected named raw files under OCA_DATA_PATH')
        result[role] = dict(path=path.relative_to(root).as_posix(), bytes=path.stat().st_size, sha256=_digest(path))
    return result


def _fingerprint(frame: pd.DataFrame) -> str:
    """Bind the actual normalized input order and values, including the market clock."""
    rows = pd.util.hash_pandas_object(frame, index=True)
    return hashlib.sha256(rows.to_numpy().tobytes()).hexdigest()


def _coverage(data: HistoryInputs, until: pd.DatetimeIndex | None) -> dict:
    pairs, trades, market = data.candidates, data.trades, data.market
    ends = pairs.expiry if until is None else until.tz_convert('UTC')
    windows = [dict(call=p.call, put=p.put, entry=p.entry.isoformat(), end=end.isoformat(), expiry=p.expiry.isoformat())
               for p, end in zip(pairs.itertuples(), ends, strict=True)]
    return dict(
        start=market.index[0].isoformat(), end=market.index[-1].isoformat(), windows=windows,
        contracts=sorted(set(pairs.call) | set(pairs.put)), trades=len(trades),
        first_trade=trades.trade_time.min().isoformat(), last_trade=trades.trade_time.max().isoformat(),
        normalized_sha256=dict(pairs=_fingerprint(pairs), trades=_fingerprint(trades), market=_fingerprint(market)),
        market_index_name=market.index.name, market_frequency=market.index.freqstr,
    )


def _metadata(header: dict, part: str) -> dict[bytes, bytes]:
    payload = json.dumps(header, sort_keys=True, allow_nan=False).encode()
    return {
        b'oca_cache_format': (NORMALIZED_OPTIONS_CACHE_FORMAT if part == 'options' else _FORMAT).encode(),
        b'oca_cache_schema_version': str(NORMALIZED_OPTIONS_CACHE_SCHEMA_VERSION).encode(),
        b'oca_dtype_policy': NORMALIZED_OPTIONS_DTYPE_POLICY.encode(),
        b'oca_ticker': header['ticker'].encode(),
        b'oca_provider': b'deribit_history',
        b'oca_component': part.encode(),
        b'oca_header_sha256': hashlib.sha256(payload).hexdigest().encode(),
    }


def _write(path: Path, frame: pd.DataFrame, header: dict, part: str) -> None:
    import pyarrow as pa
    import pyarrow.parquet as pq

    metadata = _metadata(header, part)
    if part == 'options':
        table = _to_oca_options_arrow_table(frame, metadata)
    else:
        if part == 'market':
            frame = frame.rename_axis('exchange_time').reset_index()
        table = pa.Table.from_pandas(frame, preserve_index=False, safe=True)
        table = table.replace_schema_metadata({**table.schema.metadata, **metadata})
    pq.write_table(table, path, compression='zstd', row_group_size=8192)


def _read_part(directory: Path, header: dict, part: str, info: dict, filters: list) -> pd.DataFrame:
    import pyarrow.parquet as pq

    path = directory / f'{part}.parquet'
    expected = _metadata(header, part)
    # Own the descriptor even if Arrow rejects a truncated footer. Otherwise
    # Windows can keep the staged file locked while unwinding the exception.
    with path.open('rb') as stream:
        if info['sha256'] != hashlib.file_digest(stream, 'sha256').hexdigest():
            raise ValueError(f'Invalid {part} file hash')
        stream.seek(0)
        footer = pq.read_metadata(stream)
        schema = footer.schema.to_arrow_schema()
        if any((schema.metadata or {}).get(key) != value for key, value in expected.items()):
            raise ValueError(f'Incompatible {part} metadata')
        if footer.num_rows != info['rows']:
            raise ValueError(f'Incomplete {part} file')
        if part == 'options' and not schema.equals(_get_oca_options_arrow_schema()):
            raise ValueError('Incompatible options schema')
        stream.seek(0)
        frame = pq.read_table(stream, filters=filters or None).to_pandas()
    if part == 'options':
        return _coerce_oca_options_frame(frame)
    if part == 'market':
        coverage = header['coverage']
        frame = frame.set_index('exchange_time').rename_axis(coverage['market_index_name'])
        frame.index.freq = coverage['market_frequency']
    return frame


def _read(
    directory: Path, manifest: dict, ticker: str, policy: str, times: list, contracts: Sequence[str] | None,
) -> DeribitHistory:
    header = manifest['header']
    files = manifest['files']
    if (header['ticker'] != ticker or header['generation'] != directory.name or header['settings'] != _settings(policy)
            or set(files) != set(_PARTS)):
        raise ValueError('Incompatible or incomplete Deribit generation')
    paths = {k: v['path'] for k, v in header['sources'].items()}
    if _sources(paths) != header['sources']:
        raise ValueError('Stale raw source fingerprint')
    filters = times.copy()
    if contracts is not None:
        if (isinstance(contracts, str) or not len(contracts)
                or set(contracts).difference(header['coverage']['contracts'])):
            raise ValueError('Expected a nonempty sequence of known contracts')
        filters.append(('contract', 'in', list(contracts)))
    counts = header['reconstruction']
    for part in _PARTS:
        if files[part]['rows'] != counts['market_hours' if part == 'market' else 'option_rows']:
            raise ValueError(f'Incorrect {part} row count')
    options, market, trace = (
        _read_part(directory, header, part, files[part], times if part == 'market' else filters)
        for part in _PARTS
    )
    keys = ['exchange_time', 'contract']
    if (not options[keys].equals(trace[keys]) or options.duplicated(keys).any()
            or not options.exchange_time.isin(market.index).all() or not market.index.is_unique
            or not trace.ticker.eq(ticker).all() or not trace.policy.eq(policy).all()
            or not (trace.source_time < trace.exchange_time).all()
            or not (trace.forward_source < trace.exchange_time).all()):
        raise ValueError('Inconsistent history keys, clock or provenance')
    return DeribitHistory(options, market, ticker, trace, manifest)


def build_deribit_history_cache(
    inputs: HistoryInputs, *, sources: Mapping[str, str | Path],
    active_until: pd.DatetimeIndex | None = None, policy: str = POLICY,
) -> Path:
    """Reconstruct and publish one verified local generation.

    Parameters
    ----------
    inputs : HistoryInputs
        Validated, caller-selected windows, tape and full UTC market clock.
    sources : mapping
        Logical source names and raw file paths under OCA_DATA_PATH. All files
        must remain available when loading. No raw data is copied.
    active_until : pandas.DatetimeIndex, optional
        Exclusive window ends in input order. Defaults to expiries.
    policy : str
        Versioned offline mark policy.

    Returns
    -------
    pathlib.Path
        Immutable generation manifest. Its parent name pins subsequent reads.
        The ticker's current manifest is replaced atomically after verification.
    """
    root = _root(inputs.ticker)
    settings = _settings(policy)
    raw = _sources(sources)
    result = reconstruct_deribit_history(inputs, active_until=active_until, policy=policy)
    directory = root / uuid4().hex
    header = dict(
        ticker=inputs.ticker, generation=directory.name, created_utc=pd.Timestamp.now(tz='UTC').isoformat(),
        settings=settings, sources=raw, coverage=_coverage(inputs, active_until), reconstruction=result.manifest,
    )
    frames = (result.chain_ts, result.spot_data, result.provenance)
    files = {}
    # No reader follows this unique directory until the last atomic replace.
    # On failure remove only the files owned by this attempt, never the prior generation.
    with ExitStack() as rollback:
        directory.mkdir(parents=True)
        rollback.callback(directory.rmdir)
        for part, frame in zip(_PARTS, frames, strict=True):
            path = directory / f'{part}.parquet'
            rollback.callback(path.unlink, missing_ok=True)
            _write(path, frame, header, part)
            files[part] = dict(rows=len(frame), sha256=_digest(path))
        payload = json.dumps(dict(header=header, files=files), sort_keys=True, indent=2, allow_nan=False).encode()
        staged = directory / 'manifest.tmp'
        rollback.callback(staged.unlink, missing_ok=True)
        staged.write_bytes(payload)
        check = _read(directory, json.loads(staged.read_bytes()), inputs.ticker, policy, [], None)
        for before, after in zip(frames, (check.chain_ts, check.spot_data, check.provenance), strict=True):
            pd.testing.assert_frame_equal(before, after, check_exact=True)
        saved = directory / _MANIFEST
        rollback.callback(saved.unlink, missing_ok=True)
        saved.write_bytes(payload)
        staged.replace(root / _MANIFEST)
        rollback.pop_all()
    return saved


def _bound(value: pd.Timestamp) -> pd.Timestamp:
    timestamp = pd.Timestamp(value)
    if pd.isna(timestamp) or timestamp.tzinfo is None:
        raise ValueError('Expected a timezone-aware timestamp')
    return timestamp.tz_convert('UTC').as_unit('ns')


def load_local_deribit_history(
    ticker: str, *, start: pd.Timestamp | None = None, end: pd.Timestamp | None = None,
    contracts: Sequence[str] | None = None, lookback: pd.Timedelta = pd.Timedelta(0),
    generation: str | None = None, policy: str = POLICY,
) -> DeribitHistory:
    """Read a verified local generation without fetching, writing or repairing files.

    Parameters
    ----------
    ticker : str
        BTC or ETH.
    start, end : pandas.Timestamp, optional
        Inclusive, timezone-aware valuation bounds. Market data retains any
        terminal settlement row within the interval.
    contracts : sequence of str, optional
        Restrict options and their matching provenance to these symbols.
    lookback : pandas.Timedelta
        Extend start backwards on all three panels for previous-time queries.
        The retained source timestamps may predate this bounded view.
    generation : str, optional
        Pin an immutable generation. Defaults to the last published manifest.
    policy : str
        Required reconstruction policy.

    Returns
    -------
    DeribitHistory
        Filtered frames and the manifest describing the complete generation.
    """
    root = _root(ticker)
    _settings(policy)
    start = None if start is None else _bound(start)
    end = None if end is None else _bound(end)
    lookback = pd.Timedelta(lookback)
    if pd.isna(lookback) or lookback < pd.Timedelta(0) or (start is None and lookback):
        raise ValueError('A nonnegative lookback requires a start time')
    if start is not None and end is not None and start > end:
        raise ValueError('Reversed interval')
    import pyarrow as pa

    # Arrow's inferred timestamp filter can round a pandas bound to microseconds.
    # Construct the exact nanosecond scalar before applying the Parquet predicate.
    utc = pa.timestamp('ns', tz='UTC')
    times = []
    if start is not None:
        times.append(('exchange_time', '>=', pa.scalar((start - lookback).value, type=utc)))
    if end is not None:
        times.append(('exchange_time', '<=', pa.scalar(end.value, type=utc)))
    if generation is not None and UUID(generation).hex != generation:
        raise ValueError('Invalid generation')
    payload = ((root if generation is None else root / generation) / _MANIFEST).read_bytes()
    try:
        manifest = json.loads(payload)
        key = manifest['header']['generation']
        if UUID(key).hex != key or (generation is not None and key != generation):
            raise ValueError('Mismatched generation')
        directory = root / key
        if (directory / _MANIFEST).read_bytes() != payload:
            raise ValueError('Inconsistent generation manifest')
        return _read(directory, manifest, ticker, policy, times, contracts)
    except (KeyError, TypeError, AttributeError) as exc:
        raise ValueError('Malformed history manifest') from exc
