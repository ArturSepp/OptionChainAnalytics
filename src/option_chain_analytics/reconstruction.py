"""Point-in-time reconstruction of expiry-sliced option chains."""

from typing import Dict, Literal, Optional

import numpy as np
import pandas as pd
import qis
from qis import TimePeriod
from qis.utils.np_ops import np_nonan_weighted_avg

from option_chain_analytics.option_chain import (
    ExpirySlice,
    SliceColumn,
    SlicesChain,
    UnderlyingColumn,
)
from option_chain_analytics.option_data import OptionsDataDFs


def create_chain_at_time(
    options_data: OptionsDataDFs,
    value_time: pd.Timestamp,
    time_selection: Literal['exact', 'previous'] = 'exact',
) -> Optional[SlicesChain]:
    """Reconstruct the option chain available at one observation time.

    Parameters
    ----------
    options_data : OptionsDataDFs
        Provider-normalized option observations.
    value_time : pandas.Timestamp
        Requested observation or schedule time.
    time_selection : {'exact', 'previous'}, default='exact'
        Selection policy. ``previous`` selects the latest observation at or
        before ``value_time`` and never selects a future row.

    Returns
    -------
    SlicesChain or None
        Reconstructed expiry slices, or ``None`` when no permitted observation
        exists. The chain's ``value_time`` is the actual selected feed time.

    Notes
    -----
    Forward aggregation uses open-interest weights when any nonzero weight is
    present. If all weights are zero or missing, it uses the unweighted mean of
    available forward observations, as for entirely missing open interest.
    """
    options_df = options_data.get_time_slice(
        timestamp=value_time,
        time_selection=time_selection,
    )
    if options_df.empty:
        return None

    selected_value_time = pd.Timestamp(
        options_df[SliceColumn.EXCHANGE_TIME.value].iloc[0]
    )
    expiry_slices = {}
    underlying_data = {}
    for maturity_id, maturity_df in options_df.groupby(SliceColumn.MATURITY_ID.value):
        open_interest = maturity_df[SliceColumn.OPEN_INTEREST]
        # QIS returns zero for all-zero weights; zero is not a usable forward.
        # Apply the existing missing-weight fallback to zero/missing weights too.
        if not open_interest.fillna(0.0).eq(0.0).all():
            forward = np_nonan_weighted_avg(
                a=maturity_df[SliceColumn.FORWARD_PRICE.value],
                weights=open_interest,
            )
        else:
            forward = np.nanmean(maturity_df[SliceColumn.FORWARD_PRICE.value])
        if np.isnan(forward):
            continue

        expiry_id = str(maturity_id)
        spots = maturity_df.get(SliceColumn.SPOT_PRICE)
        spot = spots.median() if spots is not None and spots.notna().any() else forward
        expiry_data = pd.Series(
            {
                UnderlyingColumn.EXPIRY_ID: expiry_id,
                UnderlyingColumn.VALUE_TIME: selected_value_time,
                UnderlyingColumn.EXPIRY: maturity_df[SliceColumn.EXPIRY].iloc[0],
                UnderlyingColumn.SPOT_PRICE: spot,
                UnderlyingColumn.UNDERLYING_INDEX: expiry_id,
                UnderlyingColumn.FORWARD_PRICE: forward,
                UnderlyingColumn.IR_RATE: 0.0,
                UnderlyingColumn.TTM: maturity_df[SliceColumn.TTM].iloc[0],
            }
        )
        expiry_slices[expiry_id] = ExpirySlice(
            options_df=maturity_df,
            undelying_data=expiry_data,
        )
        underlying_data[expiry_id] = expiry_data

    underlying_df = pd.DataFrame.from_dict(underlying_data, orient='index')
    return SlicesChain(
        options_df=options_df,
        undelying_df=underlying_df,
        expiry_slices=expiry_slices,
        value_time=selected_value_time,
    )


def create_chain_timeseries(
    options_data: OptionsDataDFs,
    dates_schedule: Optional[pd.DatetimeIndex] = None,
    time_period: Optional[TimePeriod] = None,
    freq: str = 'W-FRI',
    hour_offset: int = 8,
    time_selection: Literal['exact', 'previous'] = 'previous',
) -> Dict[pd.Timestamp, SlicesChain]:
    """Reconstruct chains along an explicit or generated point-in-time schedule.

    Parameters
    ----------
    options_data : OptionsDataDFs
        Provider-normalized option observations.
    dates_schedule : pandas.DatetimeIndex, optional
        Explicit requested timestamps.
    time_period : qis.TimePeriod, optional
        Period used to generate a schedule when ``dates_schedule`` is omitted.
    freq : str, default='W-FRI'
        Schedule frequency passed to :func:`qis.generate_dates_schedule`.
    hour_offset : int, default=8
        Schedule hour in UTC.
    time_selection : {'exact', 'previous'}, default='previous'
        Point-in-time selection policy for each requested timestamp.

    Returns
    -------
    dict[pandas.Timestamp, SlicesChain]
        Available reconstructed chains keyed by requested schedule timestamp.

    Raises
    ------
    ValueError
        If neither ``dates_schedule`` nor ``time_period`` is supplied.
    """
    if dates_schedule is None:
        if time_period is None:
            raise ValueError('time_period is required when dates_schedule is omitted')
        dates_schedule = qis.generate_dates_schedule(
            time_period=time_period,
            freq=freq,
            hour_offset=hour_offset,
        )

    chains = {}
    for timestamp in dates_schedule:
        chain = create_chain_at_time(
            options_data=options_data,
            value_time=timestamp,
            time_selection=time_selection,
        )
        if chain is not None:
            chains[timestamp] = chain
    return chains


def compute_atm_vol_skew_timeseries(chains: Dict[pd.Timestamp, SlicesChain],
                                    days_before_roll: int = 7,
                                    delta: float = 0.25
                                    ) -> pd.DataFrame:
    """Measure ATM volatility and delta skew on the earliest eligible expiry at each time.

    At scheduled time t choose the first expiry T with T >= t + days_before_roll.
    Use the chain's NEAREST rule. ATM volatility is the mean of call and put mark
    IV at the selected strike. Skew is (IV_call(delta) - IV_put(-delta)) / ln(K_call / K_put).
    Omit a time without an eligible slice or finite ATM volatility. Missing or non-finite
    skew gives NaN without removing the row.

    Parameters
    ----------
    chains : dict of pandas.Timestamp to SlicesChain
        Output of create_chain_timeseries, keyed by schedule time. A feed observation
        after its schedule time raises ValueError.
    days_before_roll : int, default 7
        Minimum remaining calendar days, including equality.
    delta : float, default 0.25
        Absolute delta strictly between zero and one half.

    Returns
    -------
    pandas.DataFrame
        Sorted value_time index with observation_time (actual feed time), expiry_id,
        expiry, dte = (T - t) in fractional days, atm_vol in decimal units and skew
        in decimal volatility per unit log-strike.
    """
    if not isinstance(chains, dict):
        raise ValueError(f"expected a dictionary of chains, got {type(chains)!r}")
    if not isinstance(days_before_roll, (int, np.integer)) or days_before_roll < 0:
        raise ValueError(f"expected non-negative integer days_before_roll, got {days_before_roll!r}")
    if not isinstance(delta, (int, float, np.integer, np.floating)) or not 0.0 < delta < 0.5:
        raise ValueError(f"expected 0 < delta < 0.5, got {delta!r}")

    columns = ['observation_time', 'expiry_id', 'expiry', 'dte', 'atm_vol', 'skew']
    offset = pd.Timedelta(days=int(days_before_roll))
    records = []
    for value_time, chain in chains.items():
        if not isinstance(value_time, pd.Timestamp) or not isinstance(chain, SlicesChain):
            raise ValueError(f"expected timestamp and chain, got {value_time!r} and {type(chain)!r}")
        if not chain.value_time <= value_time:
            raise ValueError(f"observation_time={chain.value_time!r} exceeds value_time={value_time!r}")
        boundary = value_time + offset
        eligible = [(item.expiry_time, key) for key, item in chain.expiry_slices.items()
                    if item.expiry_time >= boundary]
        if not eligible:
            continue
        expiry, slice_id = min(eligible)
        atm_vol = chain.get_atm_vol(slice_id=slice_id)
        if atm_vol is None or not np.isfinite(atm_vol):
            continue
        skew = chain.get_skew(slice_id=slice_id,
                              delta=delta)
        dte = (expiry - value_time).total_seconds() / 86_400.0
        records.append((value_time, chain.value_time, slice_id, expiry, dte, float(atm_vol),
                        float(skew) if skew is not None and np.isfinite(skew) else np.nan))

    if not records:
        return pd.DataFrame(columns=columns,
                            index=pd.DatetimeIndex([], name='value_time'))
    return pd.DataFrame(records, columns=['value_time', *columns]).set_index('value_time').sort_index()
