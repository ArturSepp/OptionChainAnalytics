"""Opt-in historical market data. Offline reads never instantiate a client."""

import gzip
import hashlib
import json
import threading
import time
import zlib
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from .history import CoverageError, HistoryError, HistoryRequest, collect

_LOCK = threading.Lock()
_NEXT = 0.0
_MAX_PAGES = 256
_TRIES = 3


class ProviderError(HistoryError):
    """The public provider could not supply this request."""


class ArchiveError(HistoryError):
    """Saved response, request or manifest does not match."""


def _hash(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _encode(value) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def _pause(method):
    global _NEXT
    with _LOCK:
        time.sleep(max(0.0, _NEXT - time.monotonic()))
        _NEXT = time.monotonic() + (1.1 if method == 'get_instruments' else 0.25)


def _get(host, method, params, timeout):
    import requests

    # Public GET only. Do not inherit .netrc authentication or follow redirects.
    with requests.Session() as session:
        session.trust_env = False
        with session.get(f'https://{host}/api/v2/public/{method}', params=params, timeout=timeout,
                         allow_redirects=False, headers={'User-Agent': 'OptionChainAnalytics-history/1'}) as response:
            return response.status_code, response.headers, response.content


def _decode(body):
    try:
        obj = json.loads(body)
    except (ValueError, UnicodeError) as exc:
        raise ProviderError('Invalid provider JSON') from exc
    if not isinstance(obj, dict) or obj.get('jsonrpc') != '2.0':
        raise ProviderError('Invalid JSON-RPC envelope')
    return obj


def _fetch(query, transport):
    error = ''
    for attempt in range(_TRIES):
        _pause(query['method'])
        wait = 2 ** attempt
        try:
            status, headers, body = transport(query['host'], query['method'], query['params'].copy(), (5, 35))
        except OSError as exc:
            error = f'Transport {type(exc).__name__} for {query["method"]}'
        else:
            if status == 200:
                obj = _decode(body)
                if 'error' not in obj and 'result' in obj:
                    return body, obj['result'], attempt + 1
                detail = obj.get('error')
                code = detail.get('code') if isinstance(detail, dict) else None
                error = f'RPC {code} for {query["method"]}'
                if code != 10028:
                    raise ProviderError(error)
            else:
                error = f'HTTP {status} for {query["method"]}'
                if status not in (408, 429, 500, 502, 503, 504):
                    raise ProviderError(error)
                retry = headers.get('Retry-After')
                if retry is not None:
                    if not str(retry).isdigit() or int(retry) > 30:
                        raise ProviderError(error + ', retry later')
                    wait = max(wait, int(retry))
        if attempt + 1 < _TRIES:
            time.sleep(wait)
    raise ProviderError(f'{error} after {_TRIES} attempts')


def _saved(directory, query):
    try:
        receipt = json.loads((directory / 'page.json').read_bytes())
        body = gzip.decompress((directory / 'response.json.gz').read_bytes())
        observed = datetime.fromisoformat(receipt['retrieved_utc'])
        if (receipt['query'] != query or receipt['sha256'] != _hash(body)
                or receipt['bytes'] != len(body) or observed.tzinfo != timezone.utc):
            raise ArchiveError('Page identity or digest mismatch')
        return receipt, _decode(body)['result']
    except (OSError, KeyError, ValueError, TypeError, EOFError, zlib.error) as exc:
        raise ArchiveError(f'Incomplete page {directory.name}') from exc


def _persist(directory, query, body, result, attempts):
    summary = {}
    if isinstance(result, dict):
        for name in ('has_more', 'records_total', 'status'):
            if name in result:
                summary[name] = result[name]
        items = result.get('trades', result.get('data', result.get('ticks', [])))
    else:
        items = result
    receipt = dict(query=query, sha256=_hash(body), bytes=len(body), attempts=attempts,
                   retrieved_utc=datetime.now(timezone.utc).isoformat(), pagination=summary,
                   items=len(items) if isinstance(items, list) else None)
    with TemporaryDirectory(dir=directory.parent) as temp:
        stage = Path(temp) / 'page'
        stage.mkdir()
        (stage / 'response.json.gz').write_bytes(gzip.compress(body, compresslevel=2, mtime=0))
        (stage / 'page.json').write_bytes(_encode(receipt))
        try:
            stage.rename(directory)
        except OSError as exc:
            raise ArchiveError('Concurrent page writer') from exc
    return receipt


def _run(request, raw_path, transport):
    spec = request.specification()
    root = Path(raw_path) / _hash(_encode(spec))
    final = root / 'manifest.json'
    published = final.is_file()
    if not published and transport is None:
        raise ArchiveError('No complete manifest for this request')
    if not published:
        root.mkdir(parents=True, exist_ok=True)
    pages = []

    def page(params):
        if len(pages) >= _MAX_PAGES:
            raise CoverageError('Request exceeded its page budget')
        query = dict(host=spec['host'], method=spec['method'], params=params)
        name = _hash(_encode(query))
        directory = root / name
        if directory.exists():
            receipt, result = _saved(directory, query)
        elif published or transport is None:
            raise ArchiveError(f'Missing published page {name}')
        else:
            body, result, attempts = _fetch(query, transport)
            receipt = _persist(directory, query, body, result, attempts)
        pages.append(dict(page=name, **receipt))
        if spec['kind'] == 'delivery' and isinstance(result, dict) and isinstance(result.get('data'), list):
            # Deribit supplies a date, not the historical publication instant.
            rows = [dict(row, available_at=receipt['retrieved_utc']) for row in result['data']]
            return dict(result, data=rows)
        return result

    records = collect(spec, page)
    manifest = dict(request=spec, pages=pages, rows=len(records), identity=root.name,
                    coverage='required_symbols' if request.kind == 'catalogue' else request.kind)
    if published:
        if final.read_bytes() != _encode(manifest):
            raise ArchiveError('Manifest does not match replayed pages')
    else:
        with TemporaryDirectory(dir=root) as temp:
            staged = Path(temp) / final.name
            staged.write_bytes(_encode(manifest))
            # Atomic create without overwriting another writer's committed manifest.
            try:
                final.hardlink_to(staged)
            except OSError as exc:
                raise ArchiveError('Cannot commit immutable manifest') from exc
    return manifest, records


def download_deribit_history(request: HistoryRequest, raw_path: Path, *, transport=None) -> dict:
    """Download one bounded public request or resume verified immutable pages.

    Parameters
    ----------
    request : HistoryRequest
        Explicit inverse instrument, route and half-open UTC range. Catalogue
        queries verify only the named subset of the public expired universe.
    raw_path : pathlib.Path
        Private destination under the caller's raw data root. A new directory
        is required for fresh observations of an already published request.
    transport : callable, optional
        Called with host, method, parameters and (connect, read) timeouts.
        Returns an HTTP status, response headers and uncompressed JSON bytes.
        The default lazily imports the optional Deribit HTTP dependency.

    Returns
    -------
    dict
        Source manifest with exact request identity and per-page provenance.
    """
    return _run(request, raw_path, _get if transport is None else transport)[0]


def load_deribit_responses(request: HistoryRequest, raw_path: Path) -> list[dict]:
    """Verify and parse saved responses without fetching or repairing anything.

    Delivery rows include available_at, the UTC observation time of the
    response. Use for diagnostics only. The exchange publication time is unknown.
    """
    return _run(request, raw_path, None)[1]
