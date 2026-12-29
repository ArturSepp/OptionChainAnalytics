"""Fetch public Deribit snapshots and load locally accumulated option history.

The archive updater queries Deribit's public instrument and order-book endpoints,
stores each raw snapshot as CSV, maps option rows into OCA's complete
``SliceColumn`` schema, and appends the normalized observations to one Feather
history per underlying. Network-only dependencies are imported lazily, so the
local history reader works without initializing a client or making a request.

Deribit option prices are inverse: BTC contracts are quoted in BTC and ETH
contracts in ETH. ``underlying_price`` is retained as both expiry forward and
USD multiplier, implied volatilities are converted from provider percentages to
decimals, and each option represents one BTC or one ETH. The separate local spot
history is read from the configured Tardis/Deribit perpetual archive.

The module owns reusable software only. Raw responses and appended histories
remain private files below OCA's configured resource directory and are never
included in the distribution.
"""
import os
import time
from typing import Any, Dict, List, Literal, Union

import numpy as np
import pandas as pd
import qis
import vanilla_option_pricers as vop

# local paths
from option_chain_analytics import local_path as lp
from option_chain_analytics.conventions import TIME_FMT, compute_time_to_maturity

# internal
from option_chain_analytics.option_chain import SliceColumn
from option_chain_analytics.option_data import OptionsDataDFs

DERIBIT_LOCAL_PATH = f"{lp.get_resource_path()}deribit{os.sep}"


def get_deribit_local_file_path(current_time: pd.Timestamp,
                                ticker: Literal['BTC', 'ETH'] = 'ETH',
                                local_path: str = DERIBIT_LOCAL_PATH
                                ) -> str:
    """Construct the raw CSV path for one timestamped Deribit snapshot.

    Parameters
    ----------
    current_time : pandas.Timestamp
        Snapshot timestamp encoded with OCA's shared ``TIME_FMT`` convention.
    ticker : {'BTC', 'ETH'}, default 'ETH'
        Deribit currency whose snapshot is being stored.
    local_path : str, default DERIBIT_LOCAL_PATH
        Destination directory from OCA's centralized resource configuration.

    Returns
    -------
    str
        Full path ``<local_path>/<ticker>_<timestamp>.csv``.
    """
    file_path = f"{local_path}{ticker}_{current_time.strftime(TIME_FMT)}.csv"
    return file_path


def get_deribit_appended_file_path(ticker: Literal['BTC', 'ETH'] = 'ETH',
                                   local_path: str = DERIBIT_LOCAL_PATH
                                   ) -> str:
    """Construct the Feather path for an appended normalized Deribit history.

    Parameters
    ----------
    ticker : {'BTC', 'ETH'}, default 'ETH'
        Deribit currency stored in the history.
    local_path : str, default DERIBIT_LOCAL_PATH
        Directory containing normalized local histories.

    Returns
    -------
    str
        Full path ``<local_path>/<ticker>_appended_options.feather``.
    """
    file_path = f"{local_path}{ticker}_appended_options.feather"
    return file_path


@qis.timer
def load_local_deribit_contract_ts_data(ticker: Union[str, Literal['BTC', 'ETH']] = 'BTC',
                                        local_path: str = DERIBIT_LOCAL_PATH
                                        ) -> Dict[str, Any]:
    """Load appended Deribit options and their local perpetual price history.

    Parameters
    ----------
    ticker : {'BTC', 'ETH'}, default 'BTC'
        Deribit option currency to load.
    local_path : str, default DERIBIT_LOCAL_PATH
        Directory containing ``<ticker>_appended_options.feather``.

    Returns
    -------
    dict[str, Any]
        Stored option ``chain_ts``, corresponding perpetual ``spot_data``, and
        ``ticker`` suitable for ``OptionsDataDFs(**result)``.

    Notes
    -----
    Older appended histories may contain ``underlying_price`` without the
    canonical ``forward_price`` alias. The loader adds that alias. When present,
    ``contract_size`` is returned as 1.0 coin for either currency, regardless of
    the stored value. The archive is never rewritten.
    """
    from option_chain_analytics.data.tardis import TARDIS_FILES_LOCAL_PATH

    if ticker not in ('BTC', 'ETH'):
        raise ValueError(f'Expected BTC or ETH, got {ticker!r}')
    file_path = f"{local_path}{ticker}_appended_options.feather"
    chain_ts = qis.load_df_from_feather(local_path=file_path,
                                        index_col=None)
    if SliceColumn.CONTRACT_SIZE.value in chain_ts.columns:
        chain_ts = chain_ts.assign(contract_size=1.0)
    if 'forward_price' not in chain_ts.columns:
        chain_ts['forward_price'] = chain_ts['underlying_price']

    spot_data = qis.load_df_from_feather(file_name=f"{ticker}_perp_data",
                                        local_path=TARDIS_FILES_LOCAL_PATH)
    return dict(chain_ts=chain_ts, spot_data=spot_data, ticker=ticker)


class DeribitApi:
    """Minimal client for Deribit's unauthenticated public option endpoints.

    Parameters
    ----------
    currency : {'BTC', 'ETH'}, default 'BTC'
        Currency supplied to the public instruments endpoint.

    Notes
    -----
    Each request is retried up to ten times because the bulk order-book loop can
    encounter transient public-endpoint failures. Authentication and trading
    endpoints are intentionally outside OCA's scope.
    For a one-off chain use :func:`fetch_deribit_options_snapshot`.
    """

    def __init__(self, currency: Literal['BTC', 'ETH'] = 'BTC'):
        """Initialize the public endpoint base URL and normalized currency."""
        self.url = 'https://www.deribit.com/api/v2/public/'
        self.currency = str.lower(currency)

    def get_live_instruments(self) -> pd.DataFrame:
        """Retrieve the current instrument catalogue for the configured currency.

        Returns
        -------
        pandas.DataFrame
            One row per live Deribit instrument with provider fields unchanged.

        Raises
        ------
        ValueError
            If no successful response is received after ten attempts.
        """
        import requests

        data = {'currency': self.currency}
        df = None
        for attempt in range(10):  # tend to break on several request
            r = requests.get(f"{self.url}get_instruments", data).json()
            if 'result' in r.keys():
                df = pd.DataFrame(r['result'])
                break
            else:
                print(f"try attempt {attempt+1}: {r}")
        if df is None:
            raise ValueError("could not get data after 10 attempts")
        return df

    def get_instruments_urls(self) -> List[str]:
        """Build one public order-book URL for every currently live instrument.

        Returns
        -------
        list[str]
            Fully qualified ``get_order_book`` URLs in catalogue order.
        """
        live_instruments = self.get_live_instruments()
        print(live_instruments)
        request_url = f"{self.url}get_order_book?instrument_name="
        url_storage = [f"{request_url}{instrument}" for instrument in live_instruments['instrument_name']]
        return url_storage

    def request_get(self, url) -> dict:
        """Request one public endpoint and return its ``result`` payload.

        Parameters
        ----------
        url : str
            Fully qualified Deribit public API URL.

        Returns
        -------
        dict or None
            Provider ``result`` payload, or ``None`` after ten failed attempts.
        """
        import requests

        out = None
        for attempt in range(10):  # tend to break on several request
            r = requests.get(url).json()
            if 'result' in r.keys():
                out = r['result']
                break
        if out is None:
            print(f"could not get data for {url} after 10 attempts")
        return out

    def fetch_live_data(self) -> pd.DataFrame:
        """Collect order books and join them to the live instrument catalogue.

        Returns
        -------
        pandas.DataFrame
            Provider order-book fields joined with static instrument metadata,
            indexed by ``instrument_name``.
        """
        from tqdm import tqdm

        live_instruments = self.get_live_instruments().set_index('instrument_name')
        raw_data = []
        request_url = f"{self.url}get_order_book?instrument_name="
        for instrument in tqdm(live_instruments.index):
            url_instrument = f"{request_url}{instrument}"
            raw_data_ = self.request_get(url_instrument)
            if raw_data_ is not None:
                raw_data.append(raw_data_)
        df = pd.DataFrame(raw_data).set_index('instrument_name')

        # stats = pd.json_normalize(df['stats']).set_index(df.index)
        # print(stats)
        # df = pd.concat([df.drop('stats', axis=1), pd.json_normalize(df['stats'])], axis=1)
        # print(df)

        df_joint = pd.concat([df, live_instruments], axis=1)

        return df_joint


def parse_deribit_options_data(df: pd.DataFrame,
                               value_time: pd.Timestamp,
                               ticker: str
                               ) -> pd.DataFrame:
    """Map one raw Deribit snapshot to the canonical option-observation schema.

    Parameters
    ----------
    df : pandas.DataFrame
        Joined live instrument and order-book response from
        :meth:`DeribitApi.fetch_live_data`.
    value_time : pandas.Timestamp
        Timestamp assigned to every observation in this atomic snapshot.
    ticker : str
        Either ``BTC`` or ``ETH``. One option represents one coin in both
        currencies. The BTC order increment is 0.1 BTC.

    Returns
    -------
    pandas.DataFrame
        Option rows containing every ``SliceColumn`` field in enum order.

    Notes
    -----
    Provider volatilities are percentages and are divided by 100. Expiry is
    converted from milliseconds to UTC, while prices remain in coin units and
    ``underlying_price`` supplies both forward and USD multiplier.
    """
    if ticker not in ('BTC', 'ETH'):
        raise ValueError(f'Expected BTC or ETH, got {ticker!r}')
    if not isinstance(df, pd.DataFrame):
        raise ValueError(f'Expected a Deribit frame, got {type(df)!r}')
    if 'kind' not in df:
        raise ValueError(f'Expected a kind column, got {list(df.columns)!r}')
    if not isinstance(value_time, pd.Timestamp) or value_time.tz is None:
        raise ValueError(f'Expected a timezone-aware value_time, got {value_time!r}')

    # 1 get all options:
    option_df = df.loc[df['kind'] == 'option'].copy()
    option_df['expiry_time'] = [pd.to_datetime(x, unit='ms', utc=True) for x in option_df['expiration_timestamp']]
    option_df[SliceColumn.EXCHANGE_TIME.value] = value_time
    option_df['ttm'] = option_df.apply(lambda x: compute_time_to_maturity(x['expiry_time'], x[SliceColumn.EXCHANGE_TIME.value]), axis=1)

    # greeks string to dict and to pd.Dataframe
    greeks = pd.DataFrame.from_dict({key: x for key, x in zip(option_df.index, option_df['greeks'].to_numpy())}, orient='index')  #.apply(ast.literal_eval).to_dict()
    stats = pd.DataFrame.from_dict({key: x for key, x in zip(option_df.index, option_df['stats'].to_numpy())}, orient='index')
    # filter to include all columns
    new_options_df = pd.concat([pd.Series(option_df.index, index=option_df.index, name=SliceColumn.CONTRACT.value),
                                pd.Series(value_time, index=option_df.index, name=SliceColumn.EXCHANGE_TIME.value),
                                option_df['underlying_index'].rename(SliceColumn.UNDERLYING_INDEX.value),
                                option_df['underlying_price'].rename(SliceColumn.FORWARD_PRICE.value),
                                option_df['underlying_price'].rename(SliceColumn.SPOT_PRICE.value),
                                option_df['underlying_price'].rename(SliceColumn.USD_MULTIPLIER.value),
                                option_df['mark_price'].rename(SliceColumn.MARK_PRICE.value),
                                option_df['best_bid_price'].rename(SliceColumn.BID_PRICE.value),
                                option_df['best_ask_price'].rename(SliceColumn.ASK_PRICE.value),
                                option_df['best_bid_amount'].rename(SliceColumn.BID_SIZE.value),
                                option_df['best_ask_amount'].rename(SliceColumn.ASK_SIZE.value),
                                0.01 * option_df['mark_iv'].rename(SliceColumn.MARK_IV.value),
                                0.01 * option_df['bid_iv'].rename(SliceColumn.BID_IV.value),
                                0.01 * option_df['ask_iv'].rename(SliceColumn.ASK_IV.value),
                                greeks['delta'].rename(SliceColumn.DELTA.value),
                                greeks['vega'].rename(SliceColumn.VEGA.value),
                                greeks['theta'].rename(SliceColumn.THETA.value),
                                greeks['gamma'].rename(SliceColumn.GAMMA.value),
                                option_df['open_interest'].rename(SliceColumn.OPEN_INTEREST.value),
                                stats['volume'].rename(SliceColumn.VOLUME.value),
                                option_df['expiry_time'].apply(lambda x: x.strftime('%d%b%Y')).rename(SliceColumn.MATURITY_ID.value),
                                option_df['strike'].rename(SliceColumn.STRIKE.value),
                                option_df['option_type'].map({'call': 'C', 'put': 'P'}).rename(SliceColumn.OPTION_TYPE.value),
                                option_df['expiry_time'].rename(SliceColumn.EXPIRY.value),
                                option_df['ttm'].rename(SliceColumn.TTM.value),
                                pd.Series(1.0, index=option_df.index, name=SliceColumn.DISCOUNT.value)
                                ], axis=1)
    new_options_df[SliceColumn.CONTRACT_SIZE.value] = 1.0
    new_options_df = new_options_df.reset_index(drop=True)
    # make sure all columns in SliceColumn exist
    new_options_df = new_options_df[[x.value for x in SliceColumn]]
    return new_options_df


def _snapshot_quote(price: float | None,
                    forward: float,
                    strike: float,
                    ttm: float,
                    side: str
                    ) -> tuple[float, float]:
    """Return a coin quote and decimal Black IV from its USD premium, price × F."""
    if price is None or not np.isfinite(price) or price <= 0.0:
        return np.nan, np.nan
    iv = vop.infer_bsm_implied_vol(forward=forward,
                                   strike=strike,
                                   ttm=ttm,
                                   given_price=price * forward,
                                   optiontype=side,
                                   discfactor=1.0)
    return price, iv


def map_deribit_summary_snapshot(instruments: List[dict],
                                 summary: List[dict],
                                 index_price: float,
                                 receipt_time: pd.Timestamp,
                                 ticker: str
                                 ) -> OptionsDataDFs:
    """Map a public option catalogue and book summary to a single UTC observation.

    Parameters
    ----------
    instruments : list of dict
        Live option catalogue, including strike, right, expiry and coins per contract.
    summary : list of dict
        Book summaries in the desired row order, one for each instrument.
    index_price : float
        Exchange index in USD per coin.
    receipt_time : pandas.Timestamp
        Timezone-aware receipt time after the last response, converted to UTC.
    ticker : {'BTC', 'ETH'}
        Currency of the inverse options.

    Returns
    -------
    OptionsDataDFs
        Panel keyed by receipt time, with a separate provider creation_time.
        Provider prices are in coins and provider mark IV is converted to decimal.
        Sizes are unavailable. The spot close is the index at the receipt key.

    Notes
    -----
    F is the provider's underlying price in USD per coin. Model bid and ask IV
    invert the USD premium F × price at unit discount. Model Greeks use mark IV
    and ACT/365. Delta is signed forward delta, gamma is per USD of F, vega is
    0.01 × dV/dσ in USD per coin per volatility point and theta is annual theta
    divided by 365 in USD per coin per day. OCA supplies no Deribit data.
    Deribit's terms apply to the caller.
    """
    if ticker not in ('BTC', 'ETH'):
        raise ValueError(f'Expected BTC or ETH, got {ticker!r}')
    if not isinstance(receipt_time, pd.Timestamp) or receipt_time.tz is None:
        raise ValueError(f'Expected a timezone-aware receipt_time, got {receipt_time!r}')
    if not isinstance(index_price, (int, float, np.number)) or not np.isfinite(index_price) or index_price <= 0:
        raise ValueError(f'Expected a positive finite index_price, got {index_price!r}')
    if not isinstance(instruments, list) or not isinstance(summary, list):
        raise ValueError(f'Expected catalogue and summary lists, got {type(instruments)!r} and {type(summary)!r}')
    receipt_time = receipt_time.tz_convert('UTC')
    try:
        catalogue = {item['instrument_name']: item for item in instruments}
        names = {item['instrument_name'] for item in summary}
    except (KeyError, TypeError) as error:
        raise ValueError('Expected instrument_name on every catalogue and summary row') from error
    if (not catalogue or catalogue.keys() != names
            or len(catalogue) != len(instruments) or len(names) != len(summary)):
        raise ValueError(f'Expected matching unique options, instruments={len(instruments)}, summary={len(summary)}')

    rows = []
    for book in summary:
        contract = book['instrument_name']
        item = catalogue[contract]
        right = item['option_type']
        if right not in ('call', 'put'):
            raise ValueError(f'Expected call or put, got {right!r}')
        side = 'C' if right == 'call' else 'P'
        expiry = pd.to_datetime(item['expiration_timestamp'], unit='ms', utc=True)
        created = pd.to_datetime(book.get('creation_timestamp'), unit='ms', utc=True)
        if pd.isna(created):
            raise ValueError(f'Missing creation_time, got {created!r}')
        if created > receipt_time:
            raise ValueError(
                f'creation_time={created} is later than receipt_time={receipt_time}. '
                'The local clock is behind the exchange clock and must be synchronised.'
            )
        if pd.isna(expiry) or expiry <= receipt_time:
            raise ValueError(f'Expected expiry after receipt, got {expiry!r}')
        ttm = compute_time_to_maturity(maturity_time=expiry,
                                       value_time=receipt_time)
        forward = float(book['underlying_price'])
        strike = float(item['strike'])
        vol = float(book['mark_iv']) / 100.0
        if not (np.isfinite(forward) and forward > 0 and np.isfinite(strike) and strike > 0):
            raise ValueError(f'Expected positive finite forward and strike, got {forward!r} and {strike!r}')
        if not np.isfinite(vol) or vol < 0:
            raise ValueError(f'Expected non-negative finite mark IV, got {vol!r}')
        bid, bid_iv = _snapshot_quote(price=book.get('bid_price'),
                                      forward=forward,
                                      strike=strike,
                                      ttm=ttm,
                                      side=side)
        ask, ask_iv = _snapshot_quote(price=book.get('ask_price'),
                                      forward=forward,
                                      strike=strike,
                                      ttm=ttm,
                                      side=side)
        model = dict(ttm=ttm,
                     forward=forward,
                     strike=strike,
                     vol=vol)
        rows.append(dict(
            contract=contract,
            exchange_time=receipt_time,
            underlying_index=book['underlying_index'],
            forward_price=forward,
            spot_price=index_price,
            usd_multiplier=forward,
            mark_price=book['mark_price'],
            bid_price=bid,
            ask_price=ask,
            bid_size=np.nan,
            ask_size=np.nan,
            mark_iv=vol,
            bid_iv=bid_iv,
            ask_iv=ask_iv,
            delta=vop.compute_bsm_vanilla_delta(**model,
                                                optiontype=side,
                                                discfactor=1.0),
            vega=0.01 * vop.compute_bsm_vanilla_vega(**model,
                                                     discfactor=1.0),
            theta=vop.compute_bsm_vanilla_theta(**model,
                                                optiontype=side,
                                                discfactor=1.0) / 365.0,
            gamma=vop.compute_bsm_vanilla_gamma(**model),
            open_interest=book['open_interest'],
            volume=book['volume'],
            mat_id=expiry.strftime('%d%b%Y'),
            strike=strike,
            optiontype=side,
            expiry=expiry,
            ttm=ttm,
            contract_size=item['contract_size'],
            discount=1.0,
            creation_time=created,
        ))
    columns = [column.value for column in SliceColumn] + ['creation_time']
    chain_ts = pd.DataFrame.from_records(rows, columns=columns)
    spot_data = pd.DataFrame({'close': [index_price]}, index=pd.DatetimeIndex([receipt_time]))
    return OptionsDataDFs(chain_ts=chain_ts,
                          spot_data=spot_data,
                          ticker=ticker)


def _snapshot_get(method: str, params: Dict[str, str]) -> dict:
    """Issue one unauthenticated GET to a public Deribit method without redirects."""
    if method not in ('get_instruments', 'get_index_price', 'get_book_summary_by_currency'):
        raise ValueError(f'Unexpected snapshot method {method!r}')
    try:
        import requests
    except ImportError as error:
        raise ImportError("Install the 'deribit' extra to fetch a live snapshot") from error

    with requests.Session() as session:
        response = session.get(url=DeribitApi().url + method,
                               params=params,
                               timeout=30,
                               allow_redirects=False)
        if response.status_code != 200:
            raise RuntimeError(f'public/{method} returned HTTP {response.status_code}')
        try:
            return response.json()
        except ValueError as error:
            raise RuntimeError(f'public/{method} returned invalid JSON') from error


def _snapshot_utc_now() -> pd.Timestamp:
    """Read the UTC receipt time after the last response."""
    return pd.Timestamp.now(tz='UTC')


def _snapshot_pause() -> None:
    """Separate successive public requests by at least 1.05 seconds."""
    time.sleep(1.05)


def fetch_deribit_options_snapshot(ticker: str = 'BTC') -> OptionsDataDFs:
    """Fetch one live option chain in three public requests, from 6.4.0.

    Parameters
    ----------
    ticker : {'BTC', 'ETH'}, default 'BTC'
        Currency of the inverse options. Requires the deribit extra.

    Returns
    -------
    OptionsDataDFs
        One row per live option in summary order. The UTC receipt time after the
        third request keys exchange_time and the spot close. The exchange's
        creation_time is retained separately and is not a quote timestamp.

    Notes
    -----
    The exchange supplies the catalogue, index, expiry forwards, coin prices,
    volume, open interest and mark IV (converted from per cent to decimal).
    Quote sizes are unavailable. Model bid and ask IV invert price × forward
    at unit discount. Model Greeks at mark IV are signed forward delta, gamma
    per USD of forward, vega in USD per coin per volatility point and theta
    in USD per coin per calendar day. The clock uses ACT/365.

    Calls are spaced by at least 1.05 seconds without retries or redirects.
    Requests use the environment's proxy and certificate settings.
    If the exchange creation time is later than the local receipt time, the
    call raises ValueError because the local clock is behind the exchange clock.
    A catalogue mismatch raises ValueError. Repeat the whole call if needed.
    OCA supplies no Deribit data. Deribit's terms apply to the caller.
    """
    if ticker not in ('BTC', 'ETH'):
        raise ValueError(f'Expected BTC or ETH, got {ticker!r}')

    def result(method: str, params: Dict[str, str]) -> Any:
        """Unwrap the JSON result without exposing the response on failure."""
        payload = _snapshot_get(method=method,
                                params=params)
        if not isinstance(payload, dict) or payload.get('result') is None:
            raise RuntimeError(f'public/{method} returned no result')
        return payload['result']

    instruments = result(method='get_instruments',
                         params={'currency': ticker, 'kind': 'option', 'expired': 'false'})
    _snapshot_pause()
    index = result(method='get_index_price',
                   params={'index_name': f'{ticker.lower()}_usd'})
    if not isinstance(index, dict) or 'index_price' not in index:
        raise RuntimeError('public/get_index_price returned no index_price')
    _snapshot_pause()
    summary = result(method='get_book_summary_by_currency',
                     params={'currency': ticker, 'kind': 'option'})
    receipt_time = _snapshot_utc_now()
    return map_deribit_summary_snapshot(instruments=instruments,
                                        summary=summary,
                                        index_price=index['index_price'],
                                        receipt_time=receipt_time,
                                        ticker=ticker)


def update_deribit_options_data(tickers: List[str] = ("ETH", "BTC"), is_print: bool = False) -> pd.Timestamp:
    """Fetch, archive, normalize, and append live Deribit option snapshots.

    Parameters
    ----------
    tickers : sequence of str, default ('ETH', 'BTC')
        Deribit currencies updated at one shared snapshot timestamp.
    is_print : bool, default False
        Print a confirmation after each ticker is persisted.

    Returns
    -------
    pandas.Timestamp
        UTC timestamp assigned to all rows written by this update.

    Notes
    -----
    This function performs network and filesystem writes. It stores the complete
    raw response as CSV before appending normalized ``SliceColumn`` rows to the
    ticker's local Feather history.
    For a one-off chain use :func:`fetch_deribit_options_snapshot`.
    """
    current_time = pd.Timestamp.utcnow()  # this is ticker
    print(f"starting deribit update at {current_time}")
    for ticker in tickers:
        # timestamps[ticker] = current_time
        df = DeribitApi(ticker).fetch_live_data()
        file_path = get_deribit_local_file_path(current_time=current_time, ticker=ticker)
        # store raw df as file
        qis.save_df_to_csv(df=df, local_path=file_path)
        parsed = parse_deribit_options_data(ticker=ticker, df=df, value_time=current_time)
        # append pars to existing data
        file_path = get_deribit_appended_file_path(ticker=ticker)
        qis.append_df_to_feather(df=parsed, local_path=file_path, index_col=None)
        if is_print:
            print(f"Data saved for {ticker}")
    return current_time
