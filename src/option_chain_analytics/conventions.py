"""Shared option-selection and timestamp conventions."""
from enum import Enum
from typing import Optional

import pandas as pd

TIME_FMT = '%Y%m%d%H%M%S'
EXPIRY_DATE_FORMAT = '%d%b%Y'
SECONDS_PER_DAY = 24*60*60  # hours, minute, seconds


class ExecutionPriceType(Enum):
    """Select the mark, the finite bid/ask midpoint or the quoted trading side."""

    MARK = 1
    MID = 2
    BID_ASK = 3


class NearestStrikeOnGrid(Enum):
    """Select a strike or signed delta on a sorted grid.

    NEAREST minimises absolute distance and takes the upper value on ties.
    MAX_OI compares the point just below the target with the first point at
    or above it. Only a strictly larger lower weight selects the lower point.
    Equal weights select the upper point. Without weights it uses NEAREST.
    BELOW and ABOVE are strictly lower and higher where possible. All four
    rules clamp to the nearest endpoint outside the grid.
    """
    NEAREST = 0
    MAX_OI = 1
    ABOVE = 2
    BELOW = 3


class StrikeSelection(Enum):
    # strike selection for a strategy
    """Choose an at-the-money contract or select by signed delta."""
    ATM = 1
    DELTA = 2


def compute_time_to_maturity(maturity_time: pd.Timestamp,
                             value_time: pd.Timestamp,
                             is_floor_at_zero: bool = True,
                             af: float = 365
                             ) -> float:
    """Compute T = (maturity_time - value_time) in seconds divided by (86,400 × af).

    Parameters
    ----------
    maturity_time : pandas.Timestamp
        Expiry time.
    value_time : pandas.Timestamp
        Valuation time in a compatible timezone.
    is_floor_at_zero : bool
        Return max(T, 0) when true.
    af : float
        Days per year, default 365.

    Returns
    -------
    float
        Time to maturity in years.
    """
    ttm = (maturity_time - value_time).total_seconds() / (af*SECONDS_PER_DAY)
    if is_floor_at_zero and ttm < 0.0:
        ttm = 0.0
    return ttm


def mat_to_timestamp(mat: str,
                     date_format: Optional[str] = None,  # deribit = "%d%b%y"
                     hour_offset: Optional[int] = 8
                     ) -> pd.Timestamp:
    """Parse a maturity string as UTC and add an optional hour offset.

    Parameters
    ----------
    mat : str
        Maturity text.
    date_format : str, optional
        Format passed to pandas.to_datetime.
    hour_offset : int, optional
        Hours added to the parsed time, default eight. None leaves it unchanged.

    Returns
    -------
    pandas.Timestamp
        UTC maturity timestamp.
    """
    mat = pd.Timestamp(pd.to_datetime(mat, format=date_format), tz='UTC')
    if hour_offset is not None:
        mat = mat + pd.to_timedelta(hour_offset, unit='h')
    return mat


def get_file_name(ticker: str, freq: Optional[str], hour_offset: Optional[int]) -> str:
    if freq is not None:
        if freq in ['h', 'H']:
            file_name = f"{ticker}_freq_{freq}"
        else:
            if hour_offset is not None:
                file_name = f"{ticker}_freq_{freq}_hour_{hour_offset}"
            else:
                file_name = f"{ticker}_freq_{freq}"
    else:
        file_name = ticker
    return file_name
