"""Provider-normalized option and futures observation containers.

``ChainTs`` owns provider-normalized observations, aligned spot data, and
point-in-time slicing. ``OptionsDataDFs`` is the long-form option-panel input
used by OCA's chain reconstruction functions.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import List, Literal, Optional, Tuple, Union

import numpy as np

# package
import pandas as pd
import qis
from qis import TimePeriod

# analytics
from option_chain_analytics.option_chain import SliceColumn


@dataclass
class ChainTs:
    """
    df collection for options and futures time series
    chain_ts must contain SliceColumn.EXCHANGE_TIME.value
    the most frequent request will be get df[contracts] at given timestamp
    to expedite request we add groupby[SliceColumn.EXCHANGE_TIME.value]
    """
    chain_ts: pd.DataFrame
    spot_data: pd.DataFrame
    ticker: str

    def __post_init__(self) -> None:
        """Index observations by exchange time and initialize cached analytics."""
        self.chain_ts_group_by_time = self.chain_ts.groupby(SliceColumn.EXCHANGE_TIME.value)
        self.ewm_vol: Optional[pd.Series] = None
        self._ewm_vol_span: Optional[float] = None

    def get_contract_data(self, contact: str) -> pd.DataFrame:
        """Return all observations for one contract identifier.

        Parameters
        ----------
        contact : str
            Contract identifier as recorded in the panel.

        Returns
        -------
        pandas.DataFrame
            Matching source rows in their original order.
        """
        df = self.chain_ts.loc[self.chain_ts[SliceColumn.CONTRACT.value] == contact, :]
        return df

    def print(self):
        """Print the option/futures panel and its aligned spot data."""
        print('chain_ts')
        print(self.chain_ts)
        print('spot_data')
        print(self.spot_data)

    def get_timeindex(self) -> pd.DatetimeIndex:
        """Return the sorted observation-time index."""
        return pd.DatetimeIndex(self.chain_ts_group_by_time.groups.keys()).sort_values()

    def get_start_end_date(self) -> TimePeriod:
        """Return the inclusive time span covered by the observations."""
        times = self.get_timeindex()
        return qis.TimePeriod(times.min(), times.max())

    def get_spot_data(self, time_period: TimePeriod = None) -> pd.DataFrame:
        """Read the aligned underlying panel.

        Parameters
        ----------
        time_period : qis.TimePeriod, optional
            Restrict rows to this time interval.

        Returns
        -------
        pandas.DataFrame
            All underlying fields in their source units.
        """
        df = self.spot_data
        if time_period is not None:
            df = time_period.locate(df)
        return df

    def load_price_data(
        self,
        time_period: Optional[TimePeriod] = None,
        data: str = 'close',
        freq: Optional[str] = 'D',
    ) -> pd.Series:
        """Return one resampled underlying series linked to this chain history.

        Parameters
        ----------
        time_period : qis.TimePeriod, optional
            Inclusive period restriction applied after resampling.
        data : str, default='close'
            Column of the aligned ``spot_data`` panel, for example ``close``,
            ``perp``, or ``funding_rate``.
        freq : str, optional, default='D'
            Pandas resampling frequency. ``None`` preserves the source timestamps.

        Returns
        -------
        pandas.Series
            Requested series from the underlying data carried by this chain object.
        """
        if data not in self.spot_data.columns:
            available = ', '.join(map(str, self.spot_data.columns))
            raise KeyError(f"underlying data column {data!r} is unavailable; found: {available}")
        price_data = self.spot_data[data]
        if freq is not None:
            price_data = price_data.resample(freq).last()
        if time_period is not None:
            price_data = time_period.locate(price_data)
        return price_data

    def get_time_slice(self,
                       timestamp: pd.Timestamp,
                       contracts: Optional[List[str]] = None,
                       time_selection: Literal['exact', 'previous'] = 'exact',
                       ) -> pd.DataFrame:
        """
        Return one point-in-time option slice.

        ``previous`` selects the latest observation at or before ``timestamp``. It
        never selects a future observation, preserving the no-look-ahead contract.

        Parameters
        ----------
        timestamp : pandas.Timestamp
            Requested observation time.
        contracts : list of str, optional
            Restrict the result to these identifiers in source order.
        time_selection : {'exact', 'previous'}
            Match the timestamp exactly or use the latest available observation.

        Returns
        -------
        pandas.DataFrame
            First quote per contract at the selected time, or an empty frame.
        """
        if time_selection not in ('exact', 'previous'):
            raise ValueError(f'unsupported time_selection={time_selection!r}')

        timestamp = pd.Timestamp(timestamp)
        selected_time = timestamp
        if timestamp not in self.chain_ts_group_by_time.groups and time_selection == 'previous':
            time_index = self.get_timeindex()
            position = time_index.get_indexer([timestamp], method='pad')[0]
            if position >= 0:
                selected_time = time_index[position]

        if selected_time in self.chain_ts_group_by_time.groups:
            df = self.chain_ts_group_by_time.get_group(selected_time)
            df = df.set_index(SliceColumn.CONTRACT.value, drop=False)
            df.index.name = 'contract'

            # remove dublicates per timestamp
            df = df.loc[~df.index.duplicated(keep='first')]

            if contracts is not None:
                df = df.iloc[np.isin(df.index, contracts, assume_unique=False), :]
        else:
            # print(f"no slice data for {timestamp}")
            df = pd.DataFrame()
        return df

    def get_spot_price(self,
                       value_time: pd.Timestamp = None,
                       index: Union[pd.DatetimeIndex, pd.Index] = None
                       ) -> Union[float, pd.Series]:
        """Look up the spot close in source price units.

        Parameters
        ----------
        value_time : pandas.Timestamp, optional
            Exact timestamp, taking precedence over index. A missing time raises KeyError.
        index : pandas.Index, optional
            Target times for forward filling.

        Returns
        -------
        float or pandas.Series
            Single close or series named for the ticker.
        """
        value = self.spot_data['close'].rename(self.ticker)
        if value_time is not None:
            if value_time in value.index:
                value = value[value_time]
            else:
                raise KeyError(f"in get_spot_price {value_time} not in {value.index}")
        elif index is not None:
            value = value.reindex(index=index, method='ffill').ffill()
        return value

    def get_spot_and_perp_price(self,
                                value_time: Optional[pd.Timestamp] = None,
                                index: Optional[Union[pd.DatetimeIndex, pd.Index]] = None
                                ) -> Tuple[Union[float, pd.Series], Union[float, pd.Series]]:
        """Return the spot close and perpetual mark in source price units.

        Parameters
        ----------
        value_time : pandas.Timestamp, optional
            Exact observation time. A missing time raises KeyError.
        index : pandas.Index, optional
            Forward-fill to this index when value_time is omitted.

        Returns
        -------
        tuple
            Spot and perpetual prices as two floats at one time, otherwise two series.
        """
        value = self.spot_data[['close', 'mark_price']]
        if value_time is not None:
            row = value.loc[value_time]
            return float(row['close']), float(row['mark_price'])
        elif index is not None:
            value = value.reindex(index=index, method='ffill').ffill()

        spot_price = value['close'].rename(self.ticker)
        perp_price = value['mark_price'].rename(self.ticker)

        return spot_price, perp_price

    def get_funding_rate(self,
                         freq: Optional[Literal['h', 'D']] = 'h',
                         index: Union[pd.DatetimeIndex, pd.Index] = None,
                         is_rescale_to_one_hour: bool = True,
                         time_period: TimePeriod = None
                         ) -> pd.Series:
        """Read the perpetual funding series expressed as fractional rates.

        The feed quotes an eight-hour rate. The hourly mode takes means in
        eight-hour bins. The daily mode sums these means within each day.

        Parameters
        ----------
        freq : {'h', 'D'} or None
            Select eight-hour means, daily sums or the original observations.
        index : pandas.Index, optional
            Reindex aggregates, carrying daily rates forward and filling remaining gaps with zero.
        is_rescale_to_one_hour : bool
            Divide the original quotes by eight when freq is None.
        time_period : qis.TimePeriod, optional
            Restrict the result after resampling.

        Returns
        -------
        pandas.Series
            Funding rates named for the underlying.
        """
        funding_rate_1h = self.spot_data['funding_rate'].rename(self.ticker)
        if freq is not None:
            funding_rate_8h = funding_rate_1h.resample('8h').mean()
            if freq == 'h':
                funding_rate = funding_rate_8h
                if index is not None:
                    funding_rate = funding_rate.reindex(index=index).fillna(0.0)
            elif freq == 'D':
                funding_rate = funding_rate_8h.resample('D').sum()
                if index is not None:
                    funding_rate = funding_rate.reindex(index=index, method='ffill').fillna(0.0)
            else:
                raise NotImplementedError(f"freq={freq}")
        else:
            # funding_rate = funding_rate_1h.cumsum(0).reindex(index=index, method='ffill').diff(1)
            funding_rate = funding_rate_1h
            if is_rescale_to_one_hour:
                funding_rate = funding_rate / 8.0  # deribit computes funding based on 8h frequency

        if time_period is not None:
            funding_rate = time_period.locate(funding_rate)

        return funding_rate

    def get_ewm_vol(self,
                    value_time: pd.Timestamp,
                    span: float = 168  # =7*24
                    ) -> float:
        """Return annualised exponentially weighted volatility of hourly log spot returns.

        For hourly closes S_t, use ``r_t = ln(S_t / S_{t-1})`` and
        ``lam = 1 - 2 / (span + 1)``. Start variance at the first squared
        return and update it as ``v_t = lam * v_{t-1} + (1 - lam) * r_t^2``.
        A change of span recomputes the cached series.

        Parameters
        ----------
        value_time : pandas.Timestamp
            Use the last observation at or before this time.
        span : float
            Smoothing span in hourly observations, default 168.

        Returns
        -------
        float
            Annualised volatility ``sqrt(24 * 365 * v_t)`` in decimal units.
            The first observation has no return and gives NaN.

        Raises
        ------
        ValueError
            If the requested time precedes the first spot observation.
        """
        first_time = self.spot_data.index[0]
        if value_time < first_time:
            raise ValueError(f'value_time {value_time} precedes the first spot observation {first_time}')

        if self.ewm_vol is None or self._ewm_vol_span != span:
            returns = np.log(self.spot_data['close']).diff()
            self.ewm_vol = qis.compute_ewm_vol(data=returns,
                                               span=span,
                                               annualize=True,
                                               annualization_factor=24.0 * 365.0)
            self._ewm_vol_span = span
        idx = self.ewm_vol.index.get_indexer([value_time], method='ffill')[0]
        return float(self.ewm_vol.iloc[idx])

    @classmethod
    def reduce(cls, obj: ChainTs, contracts: List[str]) -> ChainTs:
        """
        reduce chain to contain only given contracts
        """
        chain_ts = obj.chain_ts
        return ChainTs(chain_ts=chain_ts.loc[chain_ts[SliceColumn.CONTRACT.value].isin(contracts), :],
                       spot_data=obj.spot_data,
                       ticker=obj.ticker)


@dataclass
class FuturesChainTs(ChainTs):
    """
    implementation of futures time series data
    """
    class FuturesDataColumns(str, Enum):
        """Canonical column names for futures observations."""

        MARK_PRICE = 'mark_price'
        OPEN = 'open'
        HIGH = 'high'
        LOW = 'low'
        CLOSE = 'close'
        VOLUME = 'usd_volume'
        VOLUME_CONTRACTS = 'contract_count'
        OI_VOLUME = 'oi_value_usd'
        OI_CONTRACTS = 'oi_contract_count'


@dataclass
class OptionsDataDFs(ChainTs):
    """Store long-form option observations and aligned underlying prices.

    Rows follow SliceColumn conventions. Times are UTC, volatility is decimal
    and time to maturity is in years. Exact time selection is the default.

    Parameters
    ----------
    chain_ts : pandas.DataFrame
        Contract observations grouped by exchange_time.
    spot_data : pandas.DataFrame
        Underlying series indexed by observation time, possibly empty for quote-only feeds.
    ticker : str
        Underlying identifier.
    """

    @classmethod
    def reduce(cls, obj: OptionsDataDFs, contracts: List[str]) -> OptionsDataDFs:
        """Restrict contract rows and retain the original spot panel and ticker.

        Parameters
        ----------
        obj : OptionsDataDFs
            Source panel.
        contracts : list of str
            Contract identifiers to keep.

        Returns
        -------
        OptionsDataDFs
            Panel with matching rows in original order.
        """
        chain_ts = obj.chain_ts
        return OptionsDataDFs(chain_ts=chain_ts.loc[chain_ts[SliceColumn.CONTRACT.value].isin(contracts), :],
                              spot_data=obj.spot_data,
                              ticker=obj.ticker)
