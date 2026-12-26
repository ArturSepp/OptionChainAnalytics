"""Deterministic simulated option-chain data for examples, tests, and tutorials."""

from collections.abc import Sequence

import numpy as np
import pandas as pd
import vanilla_option_pricers as bsm

from option_chain_analytics.option_chain import SliceColumn
from option_chain_analytics.option_data import OptionsDataDFs

DEFAULT_VALUE_TIMES = (
    pd.Timestamp('2024-01-05 08:00:00', tz='UTC'),
    pd.Timestamp('2024-01-12 08:00:00', tz='UTC'),
)
DEFAULT_EXPIRIES = (
    pd.Timestamp('2024-01-12 16:00:00', tz='UTC'),
    pd.Timestamp('2024-01-19 08:00:00', tz='UTC'),
    pd.Timestamp('2024-02-16 08:00:00', tz='UTC'),
)


def _as_utc_index(values: Sequence[pd.Timestamp], name: str) -> pd.DatetimeIndex:
    index = pd.DatetimeIndex(pd.to_datetime(values))
    if index.empty:
        raise ValueError(f'{name} must not be empty')
    if index.tz is None:
        index = index.tz_localize('UTC')
    else:
        index = index.tz_convert('UTC')
    if index.has_duplicates or not index.is_monotonic_increasing:
        raise ValueError(f'{name} must be unique and increasing')
    return index


def generate_simulated_options_data(
    ticker: str = 'SYNTH',
    value_times: Sequence[pd.Timestamp] = DEFAULT_VALUE_TIMES,
    expiries: Sequence[pd.Timestamp] = DEFAULT_EXPIRIES,
    spot_prices: Sequence[float] = (100.0, 101.0),
    strike_multipliers: Sequence[float] = (0.8, 0.9, 1.0, 1.1, 1.2),
    base_vol: float = 0.20,
    skew: float = -0.12,
    term_slope: float = 0.04,
    rate: float = 0.02,
    dividend_yield: float = 0.01,
    bid_ask_iv_spread: float = 0.02,
    contract_size: float = 100.0,
) -> OptionsDataDFs:
    """Create a small deterministic panel in the native OCA schema.

    Prices and Greeks use Black-Scholes-Merton on the forward measure. The same
    contracts appear at each observation time, so time to maturity declines
    without introducing future observations. Volatility is a deterministic
    skew-and-term surface; no random generator or network access is used.

    Parameters
    ----------
    ticker : str, default ``'SYNTH'``
        Synthetic underlying identifier.
    value_times : sequence of pandas.Timestamp
        Increasing observation times. Naive values are interpreted as UTC.
    expiries : sequence of pandas.Timestamp
        Contract expiry times. Naive values are interpreted as UTC.
    spot_prices : sequence of float
        Spot price at each observation time.
    strike_multipliers : sequence of float
        Fixed strikes expressed as multiples of the first spot price.
    base_vol, skew, term_slope : float
        Decimal volatility-surface parameters.
    rate, dividend_yield : float
        Continuously compounded annual rates.
    bid_ask_iv_spread : float
        Total decimal implied-volatility spread around the mark.
    contract_size : float
        Units of underlying represented by one contract.

    Returns
    -------
    OptionsDataDFs
        Complete point-in-time option panel and aligned spot series.
    """
    ticker = ticker.upper()
    if not ticker:
        raise ValueError('ticker must not be empty')

    value_index = _as_utc_index(value_times, name='value_times')
    expiry_index = _as_utc_index(expiries, name='expiries')
    spots = np.asarray(spot_prices, dtype=float)
    strike_multipliers_array = np.asarray(strike_multipliers, dtype=float)
    if len(spots) != len(value_index):
        raise ValueError('spot_prices must have one value per observation time')
    if np.any(spots <= 0.0):
        raise ValueError('spot_prices must be positive')
    if np.any(strike_multipliers_array <= 0.0):
        raise ValueError('strike_multipliers must be positive')
    if bid_ask_iv_spread < 0.0:
        raise ValueError('bid_ask_iv_spread must be non-negative')

    strikes = spots[0] * strike_multipliers_array
    rows = []
    for time_idx, (value_time, spot) in enumerate(zip(value_index, spots)):
        for expiry_idx, expiry in enumerate(expiry_index):
            ttm = (expiry - value_time).total_seconds() / (365.0 * 24.0 * 60.0 * 60.0)
            if ttm <= 0.0:
                continue
            discount = float(np.exp(-rate * ttm))
            forward = float(spot * np.exp((rate - dividend_yield) * ttm))
            maturity_id = expiry.strftime('%d%b%Y')
            for strike_idx, strike in enumerate(strikes):
                log_moneyness = float(np.log(strike / forward))
                mark_iv = max(0.05, base_vol + skew * log_moneyness + term_slope * np.sqrt(ttm))
                bid_iv = max(0.01, mark_iv - 0.5 * bid_ask_iv_spread)
                ask_iv = mark_iv + 0.5 * bid_ask_iv_spread
                open_interest = float(1000 - 100 * abs(strike_idx - 0.5 * (len(strikes) - 1)))
                for option_type in ('C', 'P'):
                    common = dict(
                        forward=forward,
                        strike=float(strike),
                        ttm=ttm,
                        optiontype=option_type,
                        discfactor=discount,
                    )
                    mark_price = bsm.compute_bsm_vanilla_price(vol=mark_iv, **common)
                    bid_price = bsm.compute_bsm_vanilla_price(vol=bid_iv, **common)
                    ask_price = bsm.compute_bsm_vanilla_price(vol=ask_iv, **common)
                    contract = f'{ticker}-{expiry:%Y%m%d}-{option_type}-{strike:g}'
                    rows.append(
                        {
                            SliceColumn.CONTRACT.value: contract,
                            SliceColumn.EXCHANGE_TIME.value: value_time,
                            SliceColumn.UNDERLYING_INDEX.value: ticker,
                            SliceColumn.FORWARD_PRICE.value: forward,
                            SliceColumn.SPOT_PRICE.value: float(spot),
                            SliceColumn.USD_MULTIPLIER.value: 1.0,
                            SliceColumn.MARK_PRICE.value: mark_price,
                            SliceColumn.BID_PRICE.value: bid_price,
                            SliceColumn.ASK_PRICE.value: ask_price,
                            SliceColumn.BID_SIZE.value: float(10 + strike_idx),
                            SliceColumn.ASK_SIZE.value: float(12 + strike_idx),
                            SliceColumn.MARK_IV.value: mark_iv,
                            SliceColumn.BID_IV.value: bid_iv,
                            SliceColumn.ASK_IV.value: ask_iv,
                            SliceColumn.DELTA.value: bsm.compute_bsm_vanilla_delta(vol=mark_iv, **common),
                            SliceColumn.VEGA.value: bsm.compute_bsm_vanilla_vega(
                                ttm=ttm,
                                forward=forward,
                                strike=float(strike),
                                vol=mark_iv,
                                discfactor=discount,
                            ),
                            SliceColumn.THETA.value: bsm.compute_bsm_vanilla_theta(
                                vol=mark_iv,
                                discount_rate=rate,
                                **common,
                            ),
                            SliceColumn.GAMMA.value: bsm.compute_bsm_vanilla_gamma(
                                ttm=ttm,
                                forward=forward,
                                strike=float(strike),
                                vol=mark_iv,
                            ),
                            SliceColumn.OPEN_INTEREST.value: open_interest,
                            SliceColumn.VOLUME.value: float(25 + time_idx + expiry_idx + strike_idx),
                            SliceColumn.MATURITY_ID.value: maturity_id,
                            SliceColumn.STRIKE.value: float(strike),
                            SliceColumn.OPTION_TYPE.value: option_type,
                            SliceColumn.EXPIRY.value: expiry,
                            SliceColumn.TTM.value: ttm,
                            SliceColumn.CONTRACT_SIZE.value: float(contract_size),
                            SliceColumn.DISCOUNT.value: discount,
                        }
                    )

    if not rows:
        raise ValueError('no positive-time-to-maturity contracts were generated')
    chain_ts = pd.DataFrame(rows, columns=[column.value for column in SliceColumn])
    chain_ts.attrs['source'] = 'deterministic_simulation'
    spot_data = pd.DataFrame({'close': spots}, index=value_index)
    spot_data.index.name = SliceColumn.EXCHANGE_TIME.value
    spot_data.attrs['source'] = 'deterministic_simulation'
    return OptionsDataDFs(chain_ts=chain_ts, spot_data=spot_data, ticker=ticker)


def generate_simulated_options_history(
    ticker: str = 'SYNTH',
    value_times: Sequence[pd.Timestamp] | None = None,
    expiries: Sequence[pd.Timestamp] | None = None,
    strike_multipliers: Sequence[float] = tuple(np.linspace(0.72, 1.28, 17)),
    term_slope: float = 0.035,
) -> OptionsDataDFs:
    """Generate a deterministic history with a separate strike grid at each observation.

    For observation number i starting at zero, the spot in price units is
    S = 100 exp(0.0009 i + 0.018 sin(i / 4.8) - 0.009 cos(i / 8)).
    Decimal base volatility is 0.225 + 0.018 sin(i / 5.2) + 0.010 cos(i / 2.8)
    and skew per unit log-strike is -0.22 - 0.045 sin(i / 6.5) + 0.018 cos(i / 3.7).
    Each observation uses only its own inputs.

    Parameters
    ----------
    ticker : str
        Synthetic symbol, converted to upper case.
    value_times : sequence of pandas.Timestamp, optional
        Increasing observation times. Defaults to 42 business days from 5 January 2026 at 21:00 UTC.
    expiries : sequence of pandas.Timestamp, optional
        Increasing expiry times. Defaults to Fridays from 9 January to 17 April 2026 at 21:00 UTC.
        Naive timestamps on either grid are interpreted as UTC.
    strike_multipliers : sequence of float
        Positive ratios K / S, by default 17 equally spaced values from 0.72 to 1.28.
    term_slope : float
        Decimal volatility added per square root of a year to the simulated smile.

    Returns
    -------
    OptionsDataDFs
        Long-form option observations and aligned spot closes in UTC.
    """
    if not isinstance(ticker, str) or not ticker.strip():
        raise ValueError(f"expected a non-empty ticker, got {ticker!r}")
    ticker = ticker.upper()
    multipliers = np.asarray(strike_multipliers, dtype=float)
    if multipliers.ndim != 1 or not multipliers.size or not np.all(np.isfinite(multipliers) & (multipliers > 0)):
        raise ValueError(f"expected positive finite strike multipliers, got {strike_multipliers!r}")
    if not np.isfinite(term_slope):
        raise ValueError(f"expected a finite term_slope, got {term_slope!r}")
    if value_times is None:
        value_times = pd.date_range(start='2026-01-05 21:00:00',
                                    periods=42,
                                    freq='B',
                                    tz='UTC')
    if expiries is None:
        expiries = pd.date_range(start='2026-01-09 21:00:00',
                                 end='2026-04-17 21:00:00',
                                 freq='7D',
                                 tz='UTC')
    value_times = _as_utc_index(value_times, name='value_times')
    expiries = _as_utc_index(expiries, name='expiries')
    if value_times[-1] >= expiries[-1]:
        raise ValueError(f"no live expiry at {value_times[-1]!r}, last expiry is {expiries[-1]!r}")
    day_number = np.arange(len(value_times), dtype=float)
    spot_prices = 100.0 * np.exp(
        0.0009 * day_number
        + 0.018 * np.sin(day_number / 4.8)
        - 0.009 * np.cos(day_number / 8.0)
    )

    panels: list[pd.DataFrame] = []
    spots: list[pd.DataFrame] = []
    for index, (value_time, spot_price) in enumerate(zip(value_times, spot_prices)):
        base_vol = 0.225 + 0.018 * np.sin(index / 5.2) + 0.010 * np.cos(index / 2.8)
        skew = -0.22 - 0.045 * np.sin(index / 6.5) + 0.018 * np.cos(index / 3.7)
        daily_data = generate_simulated_options_data(
            ticker=ticker,
            value_times=(value_time,),
            expiries=expiries,
            spot_prices=(float(spot_price),),
            strike_multipliers=multipliers,
            base_vol=float(base_vol),
            skew=float(skew),
            term_slope=term_slope,
        )
        panels.append(daily_data.chain_ts)
        spots.append(daily_data.spot_data)

    chain_ts = pd.concat(panels, ignore_index=True)
    chain_ts.attrs['source'] = 'deterministic_simulation'
    spot_data = pd.concat(spots).sort_index()
    spot_data.attrs['source'] = 'deterministic_simulation'
    return OptionsDataDFs(chain_ts=chain_ts,
                          spot_data=spot_data,
                          ticker=ticker)
