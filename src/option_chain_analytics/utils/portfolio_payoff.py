"""
define analytics for portfolio p&l analysis
"""
# packages
from typing import Tuple

import numpy as np
import pandas as pd
import vanilla_option_pricers as bsm

from option_chain_analytics.option_chain import SliceColumn


def compute_portfolio_payoff(portfolio_report: pd.DataFrame,
                             current_spot: float,
                             spot_grid: np.ndarray = None,
                             spot_position_units: float = None,
                             change: float = 0.5,
                             total_name: str = 'Total P&L',
                             is_usd_pnl: bool = True
                             ) -> Tuple[pd.DataFrame, float]:
    """Sum intrinsic values times signed sizes on a spot grid.

    Calls pay max(S - K, 0) and puts pay max(K - S, 0). An optional
    spot position adds units × (S - current_spot). No premium is deducted.

    Parameters
    ----------
    portfolio_report : pandas.DataFrame
        Strike, optiontype (C or P) and signed sizes.
    current_spot : float
        Reference price in strike units.
    spot_grid : numpy.ndarray, optional
        Underlying prices. The default has 200 points with bounds rounded out to hundreds.
    spot_position_units : float, optional
        Signed underlying units.
    change : float
        Fractional half-width around current spot for the default grid.
    total_name : str
        Label of the aggregate column.
    is_usd_pnl : bool
        Keep USD values when true. Otherwise divide by the scenario or reference spot.

    Returns
    -------
    tuple of pandas.DataFrame and float
        Payoffs by spot and option intrinsic value at the reference spot.
    """
    if spot_grid is None:
        spot_grid = np.linspace(100.0*np.floor(current_spot*(1.0-change)/100.0), 100.0*np.ceil(current_spot*(1.0+change)/100.0), 200)
    payoff, payoff0 = np.zeros_like(spot_grid), 0.0
    for strike, optiontype, size in zip(portfolio_report[SliceColumn.STRIKE],
                                        portfolio_report[SliceColumn.OPTION_TYPE],
                                        portfolio_report['sizes']):
        if optiontype == 'C':
            payoff += size*np.maximum(spot_grid-strike, 0.0)
            payoff0 += size*np.maximum(current_spot-strike, 0.0)
        elif optiontype == 'P':
            payoff += size*np.maximum(strike-spot_grid, 0.0)
            payoff0 += size*np.maximum(strike-current_spot, 0.0)
        else:
            raise NotImplementedError
    pnl = pd.Series(payoff, index=spot_grid, name='Options Payoff')
    if spot_position_units is not None and np.abs(spot_position_units) > 0.0:
        pnl = pnl.to_frame()
        spot_pnl = (spot_grid-current_spot) * spot_position_units
        pnl['Spot P&L'] = spot_pnl
        pnl[total_name] = payoff + spot_pnl
    else:
        pnl = pnl.rename(total_name).to_frame()

    if not is_usd_pnl:
        # pnl = pnl.divide(qis.np_array_to_df_columns(spot_grid, n_col=len(pnl.columns)))
        pnl = pnl.divide(spot_grid, axis=0)
        payoff0 = payoff0 / current_spot

    return pnl, payoff0


def compute_option_portfolio_dt(portfolio_report: pd.DataFrame,
                                current_spot: float,
                                ttm: float = 0.1,
                                dt: float = 0.00,
                                spot_grid: np.ndarray = None,
                                spot_position: float = None,  # delta*size
                                change: float = 0.5,
                                vol_bump: float = 0.0,
                                total_name: str = 'Total P&L'
                                ) -> Tuple[pd.DataFrame, float]:
    """Sum size × (scenario price - mark price) over option positions.

    Black-Scholes-Merton valuation uses grid prices as forwards, remaining
    time ttm - dt and volatility mark_iv + vol_bump. The optional spot
    contribution is spot_position × (grid price - current_spot).

    Parameters
    ----------
    portfolio_report : pandas.DataFrame
        Strike, optiontype, sizes, decimal mark_iv and mark_price in model price units.
    current_spot : float
        Reference spot for the grid and underlying position.
    ttm : float
        Initial time to maturity in years.
    dt : float
        Elapsed time in years.
    spot_grid : numpy.ndarray, optional
        Underlying prices. The default has 200 points with bounds rounded out to hundreds.
    spot_position : float, optional
        Signed underlying units.
    change : float
        Fractional half-width around current spot for the default grid.
    vol_bump : float
        Additive decimal volatility change.
    total_name : str
        Label of the aggregate column.

    Returns
    -------
    tuple of pandas.DataFrame and float
        Value changes by scenario in model price units and a second value fixed at zero.
    """
    if spot_grid is None:
        spot_grid = np.linspace(100.0*np.floor(current_spot*(1.0-change)/100.0), 100.0*np.ceil(current_spot*(1.0+change)/100.0), 200)
    payoff, payoff0 = np.zeros_like(spot_grid), 0.0
    for strike, optiontype, size, vol, mark_price in zip(portfolio_report[SliceColumn.STRIKE],
                                                         portfolio_report[SliceColumn.OPTION_TYPE],
                                                         portfolio_report['sizes'],
                                                         portfolio_report[SliceColumn.MARK_IV],
                                                         portfolio_report[SliceColumn.MARK_PRICE]):
        grid_price = bsm.compute_bsm_forward_grid_prices(ttm=ttm - dt,
                                                         forwards=spot_grid,
                                                         strike=strike,
                                                         vol=vol+vol_bump,
                                                         optiontype=optiontype)
        payoff += size*(grid_price-mark_price)
    pnl = pd.Series(payoff, index=spot_grid, name='Options Payoff')
    if spot_position is not None and np.abs(spot_position) > 0.0:
        pnl = pnl.to_frame()
        spot_pnl = (spot_grid-current_spot) * spot_position
        pnl['Spot P&L'] = spot_pnl
        pnl[total_name] = payoff + spot_pnl
    else:
        pnl = pnl.rename(total_name).to_frame()

    return pnl, payoff0
