"""Query one expiry with ExpirySlice or a point-in-time collection with SlicesChain.

SliceColumn identifies premiums in feed units, decimal implied volatility (IV)
and time to maturity in years. Multiplying a premium by usd_multiplier gives
the USD price per unit. Contract size is separate. Reconstruction uses the
open-interest weighted forward F = sum(OI_i F_i) / sum(OI_i), or the mean
of available forwards when all weights are missing or zero.

A clean row has positive bid, ask, mark and forward and non-missing bid,
ask and mark IVs. The default joint grid joins puts with strike K <= F to
calls with K >= F. NEAREST chooses minimum distance (upper on ties).
MAX_OI compares the two neighbours around the left insertion point and
chooses the upper on equal interest. BELOW and ABOVE use strict neighbours
where possible and clamp to the endpoints.

At-the-money (ATM) volatility averages the available call and put mark IVs.
The slice defaults to MAX_OI and the chain to NEAREST for this volatility.
Skew is (IV_call(delta) - IV_put(-delta)) / ln(K_call / K_put).
Execution uses the mark, the finite midpoint (bid + ask) / 2 with mark
fallback, or the ask for buys and bid otherwise. Slippage is the absolute
difference from the mark after any charge. Strategy accounting lives downstream.
"""

from __future__ import annotations  # to allow class method annotations

from dataclasses import dataclass
from enum import Enum
from typing import Dict, Literal, Optional, Tuple, Union

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import qis as qis
import seaborn as sns
import vanilla_option_pricers as bsm
from numba.typed import List

# analytics
from option_chain_analytics.conventions import (
    ExecutionPriceType,
    NearestStrikeOnGrid,
    StrikeSelection,
    compute_time_to_maturity,
)


class SliceColumn(str, Enum):
    """Name the normalised contract fields in column order.

    Exchange and expiry times are UTC. Maturity is in years and implied
    volatilities are decimals. Premiums use feed units, including index points
    or underlying coin. Multiply by usd_multiplier for USD per unit and by
    contract_size separately for a contract value.
    """
    # comes from data set
    CONTRACT = 'contract'  # string
    EXCHANGE_TIME = 'exchange_time'  # pd.Timestamp  record time of quate at exchange
    UNDERLYING_INDEX = 'underlying_index'  # id of underlying asset
    FORWARD_PRICE = 'forward_price'  # price of option underlying asset = forward
    SPOT_PRICE = 'spot_price'  # spot price of underlying asset
    USD_MULTIPLIER = 'usd_multiplier'  # usd_multiplier = forward_price or 1.0
    MARK_PRICE = 'mark_price'  # option mark
    BID_PRICE = 'bid_price'  # best bid
    ASK_PRICE = 'ask_price'   # best ask
    BID_SIZE = 'bid_size'
    ASK_SIZE = 'ask_size'
    MARK_IV = 'mark_iv'  # float
    BID_IV = 'bid_iv'  # float
    ASK_IV = 'ask_iv'  # float
    DELTA = 'delta'  # float
    VEGA = 'vega'  # float
    THETA = 'theta'  # float
    GAMMA = 'gamma'  # float
    OPEN_INTEREST = 'open_interest'  # number of open contratcs,  float
    VOLUME = 'volume'  # float
    MATURITY_ID = 'mat_id'  # str maturity id
    STRIKE = 'strike'  # float
    OPTION_TYPE = 'optiontype'  # {'C', 'P'}
    EXPIRY = 'expiry'  # pd.Timestamp
    TTM = 'ttm'  # float
    CONTRACT_SIZE = 'contract_size'  # float
    DISCOUNT = 'discount'  # float


class UnderlyingColumn(str, Enum):
    """
    mandatory field for underlying data
    """
    EXPIRY_ID = 'expiry_id'
    VALUE_TIME = 'value_time'
    EXPIRY = 'expiry'
    SPOT_PRICE = 'spot_price'
    UNDERLYING_INDEX = 'underlying_index'
    FORWARD_PRICE = 'forward_price'
    IR_RATE = 'ir_rate'
    TTM = 'ttm'


def get_clean_slice(df: pd.DataFrame) -> pd.DataFrame:
    cond = (df[SliceColumn.MARK_PRICE] > 0.0) \
           & (df[SliceColumn.BID_PRICE] > 0.0) & (df[SliceColumn.ASK_PRICE] > 0.0)  \
           & (df[SliceColumn.FORWARD_PRICE] > 0.0)
    # cond = (df[SliceColumn.MARK_PRICE] > 0.0)
    vol_cond = (df[SliceColumn.BID_IV].isna() == False) & (df[SliceColumn.ASK_IV].isna() == False)\
               & (df[SliceColumn.MARK_IV].isna() == False)
    cond = np.logical_and(cond, vol_cond)
    clean_df = df[cond]
    return clean_df


@dataclass
class ExpirySlice:
    """Index one expiry's calls and puts by strike.

    Within each side, sort by strike and keep the last duplicate. The clean
    filter requires positive bid, ask, mark and forward and non-missing bid,
    ask and mark IVs. The default joint slice includes puts at K <= F and calls
    at K >= F. Here K is strike and F is the supplied expiry forward.

    Parameters
    ----------
    options_df : pandas.DataFrame
        Contract rows for this expiry in SliceColumn units.
    undelying_data : pandas.Series
        Expiry identifier, times, forward and maturity in years.
    is_force_all_columns_data : bool
        Require every SliceColumn value, allowing additional source columns.
    """
    options_df: pd.DataFrame  # set of call and put options data with columns enlisted in SliceColumn
    undelying_data: pd.Series  # data of the underlying asset with index ensisted in UnderlyingColumn
    is_force_all_columns_data: bool = False  # make sure that options_df contains all required columns

    def __post_init__(self) -> None:
        """Check required columns when requested and index each option side by strike."""
        if self.is_force_all_columns_data:
            required = np.array([column.value for column in SliceColumn])
            missing = required[~np.isin(required, self.options_df.columns)]
            if missing.size:
                raise ValueError(f"missing column data {missing.tolist()}")

        self.expiry_id = self.undelying_data[UnderlyingColumn.EXPIRY_ID]
        self.value_time = self.undelying_data[UnderlyingColumn.VALUE_TIME]
        self.expiry_time = self.undelying_data[UnderlyingColumn.EXPIRY]
        self.forward = self.undelying_data[UnderlyingColumn.FORWARD_PRICE]
        self.ttm = self.undelying_data[UnderlyingColumn.TTM]
        # for easy of searching contracts by strike, reindex call and puts using strikes
        self.calls = self.options_df.loc[self.options_df[SliceColumn.OPTION_TYPE.value] == 'C', :].sort_values(
            by=SliceColumn.STRIKE).set_index(SliceColumn.STRIKE, drop=False)
        self.calls = self.calls.loc[~self.calls.index.duplicated(keep='last')]  # exclude dublicates

        self.puts = self.options_df.loc[self.options_df[SliceColumn.OPTION_TYPE.value] == 'P', :].sort_values(
            by=SliceColumn.STRIKE).set_index(SliceColumn.STRIKE, drop=False)
        self.puts = self.puts.loc[~self.puts.index.duplicated(keep='last')]  # exclude dublicates

    def print(self) -> None:
        """Print the expiry, observation time, forward, calls and puts."""
        print(f"expiry_id={self.expiry_id},\n"
              f"future_price={self.forward},\n"
              f"value_time={self.value_time},\n"
              f"expiry_time={self.expiry_time}\n")
        print(f"calls=\n{self.calls}")
        print(f"puts=\n{self.puts}")

    def get_options_df(self, contracts: Optional[List[str]] = None) -> pd.DataFrame:
        """Copy the quotes and index them by contract, retaining the identifier column.

        Parameters
        ----------
        contracts : list of str, optional
            Select these contracts in the supplied order.

        Returns
        -------
        pandas.DataFrame
            Contract rows in the original quote units.
        """
        options_df = self.options_df.copy()
        options_df = options_df.set_index(SliceColumn.CONTRACT, drop=False)
        if contracts is not None:
            options_df = options_df.loc[contracts, :]
        return options_df

    def get_future_price(self) -> float:
        """Return the supplied expiry forward in underlying price units."""
        return self.forward

    def get_ttm(self) -> float:
        """Return time to expiry in years."""
        return self.ttm

    def get_usd_mark(self) -> pd.Series:
        """Return mark_price times usd_multiplier in USD per unit."""
        return self.options_df[SliceColumn.MARK_PRICE].multiply(self.options_df[SliceColumn.USD_MULTIPLIER])

    def get_usd_ask(self) -> pd.Series:
        """Return ask_price times usd_multiplier in USD per unit."""
        return self.options_df[SliceColumn.ASK_PRICE].multiply(self.options_df[SliceColumn.USD_MULTIPLIER])

    def get_mid_bid_ask(self) -> pd.Series:
        """Return (bid + ask) / 2 times the USD multiplier, using the mark for a non-finite side."""
        midpoint = _select_execution_price(contract_data=self.options_df,
                                           execution_price_type=ExecutionPriceType.MID)
        return midpoint.multiply(self.options_df[SliceColumn.USD_MULTIPLIER])

    def get_call_slice(self,
                       is_filtered: bool = True,
                       min_call_strike: float = None,
                       max_call_strike: float = None,
                       index_by_contract: bool = False
                       ) -> pd.DataFrame:
        """Return calls within the inclusive strike bounds.

        Parameters
        ----------
        is_filtered : bool
            Require positive bid, ask, mark and forward and non-missing bid, ask and mark IV.
        min_call_strike, max_call_strike : float, optional
            Lower and upper strike in underlying price units.
        index_by_contract : bool
            Index non-empty results by contract instead of strike.

        Returns
        -------
        pandas.DataFrame
            Matching calls in ascending strike order.
        """
        if is_filtered:
            df = get_clean_slice(df=self.calls)
        else:
            df = self.calls
        if min_call_strike is not None:
            df = df.loc[df[SliceColumn.STRIKE] >= min_call_strike, :]
        if max_call_strike is not None:
            df = df.loc[df[SliceColumn.STRIKE] <= max_call_strike, :]
        if not df.empty and index_by_contract is True:
            df = df.set_index(SliceColumn.CONTRACT, drop=False)
        return df

    def get_put_slice(self,
                      is_filtered: bool = True,
                      index_by_contract: bool = False,
                      max_put_strike: Optional[float] = None,
                      min_put_strike: Optional[float] = None,
                      delta_floor: Optional[float] = None
                      ) -> pd.DataFrame:
        """Return puts within the inclusive strike bounds.

        Parameters
        ----------
        is_filtered : bool
            Require positive bid, ask, mark and forward and non-missing bid, ask and mark IV.
        min_put_strike, max_put_strike : float, optional
            Lower and upper strike in underlying price units.
        index_by_contract : bool
            Index non-empty results by contract instead of strike.
        delta_floor : float, optional
            Keep puts with signed delta at or below this value.

        Returns
        -------
        pandas.DataFrame
            Matching puts in ascending strike order.
        """
        if is_filtered:
            df = get_clean_slice(df=self.puts)
        else:
            df = self.puts
        if max_put_strike is not None:
            df = df.loc[df[SliceColumn.STRIKE] <= max_put_strike, :]
        if min_put_strike is not None:
            df = df.loc[df[SliceColumn.STRIKE] >= min_put_strike, :]
        if delta_floor is not None:
            df = df.loc[df[SliceColumn.DELTA] <= delta_floor, :]
        if not df.empty and index_by_contract is True:
            df = df.set_index(SliceColumn.CONTRACT, drop=False)
        return df

    def get_joint_slice(self,
                        index_by_contract: bool = False,
                        delta_bounds: Tuple[Optional[float], Optional[float]] = None,
                        is_filtered: bool = True,
                        min_put_strike: Optional[float] = None,
                        max_put_strike: Optional[float] = None,
                        max_call_strike: Optional[float] = None,
                        min_call_strike: Optional[float] = None,
                        forward_ref: float = None
                        ) -> pd.DataFrame:
        """Join puts with K <= F to calls with K >= F, including both sides at equality.

        Parameters
        ----------
        index_by_contract : bool
            Use contract identifiers in place of strikes.
        delta_bounds : tuple of float, optional
            Maximum put and minimum call delta. Either bound may be None.
        is_filtered : bool
            Apply the clean quote filter before joining.
        min_put_strike, max_put_strike : float, optional
            Inclusive put limits. An explicit maximum replaces the forward cut.
        max_call_strike, min_call_strike : float, optional
            Inclusive call limits. An explicit minimum replaces the forward cut.
        forward_ref : float, optional
            Reference F in strike units. A missing or zero reference uses the slice forward.

        Returns
        -------
        pandas.DataFrame
            Put rows followed by call rows, empty if either initial wing is empty.
        """
        put_wing = self.get_put_slice(index_by_contract=index_by_contract, is_filtered=is_filtered,
                                      max_put_strike=max_put_strike, min_put_strike=min_put_strike)
        call_wing = self.get_call_slice(index_by_contract=index_by_contract, is_filtered=is_filtered,
                                        min_call_strike=min_call_strike, max_call_strike=max_call_strike)
        if put_wing.empty or call_wing.empty:
            joint_slice = pd.DataFrame()
        else:
            forward_ref = forward_ref or self.forward
            if max_put_strike is not None:  # the put wing cut is done inside get_put_slice
                put_wing = put_wing
            else:
                put_wing = put_wing.loc[put_wing[SliceColumn.STRIKE] <= forward_ref, :]

            if delta_bounds is not None and delta_bounds[0] is not None:
                put_wing = put_wing.loc[put_wing[SliceColumn.DELTA] <= delta_bounds[0], :]

            if min_call_strike is not None:     # the call wing cut is done inside get_call_slice
                call_wing = call_wing
            else:
                call_wing = call_wing.loc[call_wing[SliceColumn.STRIKE] >= forward_ref, :]

            if delta_bounds is not None and delta_bounds[1] is not None:
                call_wing = call_wing.loc[call_wing[SliceColumn.DELTA] >= delta_bounds[1], :]
            joint_slice = pd.concat([put_wing, call_wing], axis=0)  # stitch together
        return joint_slice

    def get_bid_mark_ask_vols(self,
                              is_delta_space: bool = False,
                              delta_bounds: Tuple[Optional[float], Optional[float]] = None,
                              is_filtered: bool = True,
                              drop_same_deltas: bool = True  # in delta space deep oot options end up with same delta
                              ) -> Tuple[Optional[pd.DataFrame], Optional[pd.Series]]:
        """Extract the decimal bid, mark and ask IVs of the joint slice.

        Parameters
        ----------
        is_delta_space : bool
            Index by signed delta instead of strike.
        delta_bounds : tuple of float, optional
            Maximum put delta and minimum call delta.
        is_filtered : bool
            Apply the clean quote filter before combining wings.
        drop_same_deltas : bool
            In delta space round to four decimals and keep the first row per rounded delta.

        Returns
        -------
        tuple
            IV frame and aligned strikes, or two None values for an empty slice.
        """
        df = self.get_joint_slice(delta_bounds=delta_bounds, is_filtered=is_filtered)
        if not df.empty:
            if is_delta_space:
                df1 = df[[SliceColumn.DELTA, SliceColumn.BID_IV, SliceColumn.MARK_IV, SliceColumn.ASK_IV, SliceColumn.STRIKE]].set_index(
                    SliceColumn.DELTA)
                if drop_same_deltas:
                    df1.index = np.around(df1.index, decimals=4)
                    df1 = df1[~df1.index.duplicated(keep='first')]
            else:
                df1 = df[[SliceColumn.STRIKE, SliceColumn.BID_IV, SliceColumn.MARK_IV, SliceColumn.ASK_IV]].set_index(
                    SliceColumn.STRIKE, drop=False)

            strikes = df1[SliceColumn.STRIKE]
            df1 = df1.drop(SliceColumn.STRIKE, axis=1)
            return df1, strikes
        else:
            return None, None

    def get_vols_with_logstrikes(self,
                                 is_delta_space: bool = False,
                                 delta_bounds: Tuple[Optional[float], Optional[float]] = None,
                                 is_filtered: bool = True,
                                 vol_type: Literal[SliceColumn.BID_IV, SliceColumn.MARK_IV, SliceColumn.ASK_IV] = SliceColumn.ASK_IV
                                 ) -> Tuple[pd.Series, np.ndarray]:
        """Return decimal IV and ln(index / F) for the joint slice.

        The default index is strike K. In delta space the code uses signed delta
        in place of K, so put entries can give invalid logarithms.

        Parameters
        ----------
        is_delta_space : bool
            Index by signed delta instead of strike.
        delta_bounds : tuple of float, optional
            Maximum put delta and minimum call delta.
        is_filtered : bool
            Apply the clean quote filter before combining wings.
        vol_type : SliceColumn
            IV column, default ASK_IV.

        Returns
        -------
        tuple
            IV series and dimensionless log ratios.
        """
        df1, strikes = self.get_bid_mark_ask_vols(is_delta_space=is_delta_space,
                                                  delta_bounds=delta_bounds,
                                                  is_filtered=is_filtered)
        vols = df1[vol_type]
        log_strikes = np.log(vols.index.to_numpy() / self.forward)
        return vols, log_strikes

    def get_atm_vol(self, nearest_strike_on_grid: NearestStrikeOnGrid = NearestStrikeOnGrid.MAX_OI) -> float:
        """Return the mean of available ATM call and put mark IVs in decimal units.

        With two sides, ATM = (IV_call + IV_put) / 2. Use the available side
        when only one exists.

        Parameters
        ----------
        nearest_strike_on_grid : NearestStrikeOnGrid
            Grid selection rule, MAX_OI by default.

        Returns
        -------
        float
            Decimal volatility or NaN when neither side is available.
        """
        contract_ids = (
            self.get_atm_call_id(nearest_strike_on_grid=nearest_strike_on_grid),
            self.get_atm_put_id(nearest_strike_on_grid=nearest_strike_on_grid),
        )
        vols = [
            self.options_df.loc[
                self.options_df[SliceColumn.CONTRACT].eq(contract_id),
                SliceColumn.MARK_IV,
            ].iloc[0]
            for contract_id in contract_ids
            if contract_id is not None
        ]
        return float(np.nanmean(vols)) if vols else np.nan

    def get_atm_option_strike(self,
                              nearest_strike_on_grid: NearestStrikeOnGrid = NearestStrikeOnGrid.MAX_OI
                              ) -> Optional[float]:
        """Select the strike around the forward on the clean joint grid.

        Parameters
        ----------
        nearest_strike_on_grid : NearestStrikeOnGrid
            Grid selection rule, MAX_OI by default.

        Returns
        -------
        float or None
            Strike in underlying price units, or None on an empty grid.
        """
        joint_slice = self.get_joint_slice(is_filtered=True)
        if not joint_slice.empty:
            a = joint_slice[SliceColumn.STRIKE].to_numpy()
            if nearest_strike_on_grid == NearestStrikeOnGrid.MAX_OI:
                weight = joint_slice[SliceColumn.OPEN_INTEREST].to_numpy()
            else:
                weight = None
            idx = find_idx_nearest_element(value=self.forward, a=a, weight=weight, nearest_strike_on_grid=nearest_strike_on_grid)
            return joint_slice.index[idx]
        else:
            return None

    def _get_atm_contract_id(
        self,
        option_slice: pd.DataFrame,
        nearest_strike_on_grid: NearestStrikeOnGrid,
    ) -> Optional[str]:
        """Return the selected ATM contract, tolerating asymmetric strike grids."""
        if option_slice.empty:
            return None
        target_strike = self.get_atm_option_strike(nearest_strike_on_grid=nearest_strike_on_grid)
        if target_strike is None:
            target_strike = self.forward
        if target_strike not in option_slice.index:
            strikes = option_slice.index.to_numpy(float)
            idx = find_idx_nearest_element(
                value=target_strike,
                a=strikes,
                nearest_strike_on_grid=NearestStrikeOnGrid.NEAREST,
            )
            target_strike = option_slice.index[idx]
        return option_slice.loc[target_strike, SliceColumn.CONTRACT]

    def get_atm_call_id(self, nearest_strike_on_grid: NearestStrikeOnGrid = NearestStrikeOnGrid.MAX_OI) -> Optional[str]:
        """Find the clean ATM call, using the nearest available strike on an asymmetric grid.

        Parameters
        ----------
        nearest_strike_on_grid : NearestStrikeOnGrid
            Grid selection rule, MAX_OI by default.

        Returns
        -------
        str or None
            Contract identifier, or None without a clean call.
        """
        return self._get_atm_contract_id(
            option_slice=self.get_call_slice(is_filtered=True),
            nearest_strike_on_grid=nearest_strike_on_grid,
        )

    def get_atm_put_id(self, nearest_strike_on_grid: NearestStrikeOnGrid = NearestStrikeOnGrid.MAX_OI) -> Optional[str]:
        """Find the clean ATM put, using the nearest available strike on an asymmetric grid.

        Parameters
        ----------
        nearest_strike_on_grid : NearestStrikeOnGrid
            Grid selection rule, MAX_OI by default.

        Returns
        -------
        str or None
            Contract identifier, or None without a clean put.
        """
        return self._get_atm_contract_id(
            option_slice=self.get_put_slice(is_filtered=True),
            nearest_strike_on_grid=nearest_strike_on_grid,
        )

    def get_put_delta_strike(self,
                             delta: float = -0.25,
                             nearest_strike_on_grid: NearestStrikeOnGrid = NearestStrikeOnGrid.MAX_OI
                             ) -> Optional[float]:
        """Select a clean put by signed delta.

        Parameters
        ----------
        delta : float
            Target put delta, default -0.25.
        nearest_strike_on_grid : NearestStrikeOnGrid
            Grid selection rule, MAX_OI by default.

        Returns
        -------
        float or None
            Strike in underlying price units, or None without a clean put.
        """
        put_wing = self.get_put_slice(is_filtered=True)
        a = put_wing[SliceColumn.DELTA].to_numpy()
        if a.shape[0] > 0:
            if nearest_strike_on_grid == NearestStrikeOnGrid.MAX_OI:
                weight = put_wing[SliceColumn.OPEN_INTEREST].to_numpy()
            else:
                weight = None
            idx = find_idx_nearest_element(value=delta, a=a, weight=weight, nearest_strike_on_grid=nearest_strike_on_grid)
            return put_wing.index[idx]
        else:
            return None

    def get_put_delta_option_id(self,
                                delta: float = -0.25,
                                nearest_strike_on_grid: NearestStrikeOnGrid = NearestStrikeOnGrid.MAX_OI
                                ) -> Optional[str]:
        """Select a clean put by signed delta.

        Parameters
        ----------
        delta : float
            Target put delta, default -0.25.
        nearest_strike_on_grid : NearestStrikeOnGrid
            Grid selection rule, MAX_OI by default.

        Returns
        -------
        str or None
            Contract identifier, or None without a clean put.
        """
        strike = self.get_put_delta_strike(delta=delta, nearest_strike_on_grid=nearest_strike_on_grid)
        if strike is not None:
            return self.puts.loc[strike, SliceColumn.CONTRACT]
        else:
            return None

    def get_call_delta_strike(self,
                              delta: float = 0.25,
                              nearest_strike_on_grid: NearestStrikeOnGrid = NearestStrikeOnGrid.MAX_OI
                              ) -> Optional[float]:
        """Select a clean call by signed delta.

        Parameters
        ----------
        delta : float
            Target call delta, default 0.25.
        nearest_strike_on_grid : NearestStrikeOnGrid
            Grid selection rule, MAX_OI by default.

        Returns
        -------
        float or None
            Strike in underlying price units, or None without a clean call.
        """
        call_wing = self.get_call_slice(is_filtered=True)
        a = call_wing[SliceColumn.DELTA].to_numpy()
        if a.shape[0] > 0:
            if nearest_strike_on_grid == NearestStrikeOnGrid.MAX_OI:
                weight = call_wing[SliceColumn.OPEN_INTEREST].to_numpy()
            else:
                weight = None
            idx = find_idx_nearest_element(value=delta, a=a, weight=weight, nearest_strike_on_grid=nearest_strike_on_grid)
            return call_wing.index[idx]
        else:
            return None

    def get_call_delta_option_id(self, delta: float = 0.25,
                                 nearest_strike_on_grid: NearestStrikeOnGrid = NearestStrikeOnGrid.MAX_OI
                                 ) -> Optional[str]:
        """Select a clean call by signed delta.

        Parameters
        ----------
        delta : float
            Target call delta, default 0.25.
        nearest_strike_on_grid : NearestStrikeOnGrid
            Grid selection rule, MAX_OI by default.

        Returns
        -------
        str or None
            Contract identifier, or None without a clean call.
        """
        strike = self.get_call_delta_strike(delta=delta, nearest_strike_on_grid=nearest_strike_on_grid)
        if strike is not None:
            return self.calls.loc[strike, SliceColumn.CONTRACT]
        else:
            return None

    def get_slice_open_interest(self) -> pd.DataFrame:
        """Return open interest in contracts by strike, with P and C columns for puts and calls."""
        calls = self.calls[SliceColumn.OPEN_INTEREST].rename('C')
        puts = self.puts[SliceColumn.OPEN_INTEREST].rename('P')
        df = pd.concat([puts, calls], axis=1)
        return df


@dataclass
class SlicesChain:
    """Query the expiry slices of one observed chain in ascending maturity order.

    At reconstruction the slice forward is F = sum(OI_i F_i) / sum(OI_i)
    with open interest OI. With missing or zero weights throughout, use the
    unweighted mean of available forwards.

    Parameters
    ----------
    options_df : pandas.DataFrame
        Quotes indexed by contract identifier.
    undelying_df : pandas.DataFrame
        One row of underlying data per expiry identifier.
    expiry_slices : dict of str to ExpirySlice
        Slices keyed by maturity identifier.
    value_time : pandas.Timestamp
        Actual observation time, which can precede a scheduled query.
    """
    options_df: pd.DataFrame   # all options data index = all contracts, columns = SliceColumn
    undelying_df: pd.DataFrame   # spot, rate ttm index= slice ids, columns = UnderlyingColumn
    expiry_slices: Dict[str, ExpirySlice]  # arranged expiry slices, equivalent to options_df.groupby(expiry_id)
    value_time: pd.Timestamp  # valu_time of the chain

    def __post_init__(self):
        # sort by maturities
        mats = {key: eslice.get_ttm() for key, eslice in self.expiry_slices.items()}
        sorted_dds_dict = dict(sorted(mats.items(), key=lambda item: item[1]))
        self.expiry_slices = {k: self.expiry_slices[k] for k in sorted_dds_dict.keys()}  # sorded {Slice_id: ExpirySlice}
        self.expiry_maturities = {k: v.get_ttm() for k, v in self.expiry_slices.items()}  # {Slice_id: ttm}
        self.expiry_times = {v.expiry_time: k for k, v in self.expiry_slices.items()}  # {expiry time: slice id}  # useful to find sices by maturity dates

    def print_slices_id(self) -> None:
        """Print one identifier per expiry in maturity order."""
        for key in self.expiry_slices.keys():
            print(key)

    def get_expiry_slice(self, slice_id: str) -> ExpirySlice:
        """Look up a slice by identifier, raising KeyError if absent.

        Parameters
        ----------
        slice_id : str
            Expiry identifier in the chain.

        Returns
        -------
        ExpirySlice
            The selected slice.
        """
        if slice_id in self.expiry_slices.keys():
            return self.expiry_slices[slice_id]
        else:
            raise KeyError(f"{slice_id} not in {self.expiry_slices.keys()}")

    def get_slice_id_for_mat_date(self, mat_date: pd.Timestamp, is_normalized: bool = False) -> Optional[str]:
        """Match an expiry time to its identifier.

        Parameters
        ----------
        mat_date : pandas.Timestamp
            Target maturity.
        is_normalized : bool
            Compare normalised dates after dropping timezone information.

        Returns
        -------
        str or None
            Matched identifier, or None for a missing expiry.
        """
        if is_normalized:  # can find maturity without hour and tz info
            mat_date = mat_date.normalize().tz_convert(None)
            expiry_times = {k.normalize().tz_convert(None): v for k, v in self.expiry_times.items()}  # {expiry time: slice id}  # useful to find sices by maturity dates
        else:
            expiry_times = self.expiry_times
        if mat_date in expiry_times.keys():
            return expiry_times[mat_date]
        else:
            return None

    def get_slice_id_for_mat_dates(self, mat_dates: Union[List[pd.Timestamp], pd.DatetimeIndex],
                                   is_apply_open_interest_filter: bool = False,
                                   is_normalized: bool = True  # does not depend on expiry date
                                   ) -> List[str]:
        """Collect matching expiries in input order and omit missing dates.

        Parameters
        ----------
        mat_dates : sequence of pandas.Timestamp
            Target maturity dates.
        is_apply_open_interest_filter : bool
            Exclude empty clean joint slices and those below 1,000 contracts of total open interest.
        is_normalized : bool
            Match normalised dates by default. False requires exact expiry timestamps.

        Returns
        -------
        list of str
            Selected maturity identifiers.
        """
        slice_ids = []
        for mat_date in mat_dates:
            slice_id = self.get_slice_id_for_mat_date(mat_date=mat_date, is_normalized=is_normalized)
            # by default remove slices with less than 1000 - typical for just rolled contracts
            if slice_id is not None and is_apply_open_interest_filter:
                slice_t = self.expiry_slices[slice_id].get_joint_slice(is_filtered=True)
                if slice_t.empty:
                    slice_id = None
                else:
                    if np.nansum(slice_t[SliceColumn.OPEN_INTEREST]) < 1000.0:
                        slice_id = None
            if slice_id is not None:
                slice_ids.append(slice_id)
        return slice_ids

    def get_next_slice_after_date(self, mat_date: pd.Timestamp) -> str:
        """Find the first maturity at or after the date, capped at the last expiry.

        Parameters
        ----------
        mat_date : pandas.Timestamp
            Target maturity time, compared in ACT/365 years from the chain time.

        Returns
        -------
        str
            Slice identifier. An empty chain raises ValueError.
        """
        if not self.expiry_maturities:
            raise ValueError(f"empty chain at {self.value_time!r} has no expiry for {mat_date!r}")
        ttm = compute_time_to_maturity(maturity_time=mat_date, value_time=self.value_time)
        a = np.array(list(self.expiry_maturities.values()))
        idx = np.searchsorted(a=a, v=ttm, side='left')
        return list(self.expiry_maturities)[min(idx, len(a) - 1)]

    def get_atm_call_id(self,
                        mat_date: pd.Timestamp = None,
                        slice_id: str = None,
                        nearest_strike_on_grid: NearestStrikeOnGrid = NearestStrikeOnGrid.MAX_OI
                        ) -> str:
        """Find the clean ATM call, using the nearest available strike on an asymmetric grid.

        Parameters
        ----------
        mat_date : pandas.Timestamp, optional
            Exact maturity time when no identifier is supplied.
        slice_id : str, optional
            Expiry identifier, taking precedence over the date.
        nearest_strike_on_grid : NearestStrikeOnGrid
            Grid selection rule, MAX_OI by default.

        Returns
        -------
        str or None
            Contract identifier, or None without a clean call.
        """
        if slice_id is None and mat_date is None:
            raise ValueError("provide slice_id or mat_date")
        if slice_id is None:
            slice_id = self.get_slice_id_for_mat_date(mat_date)
        slice_t = self.expiry_slices[slice_id]
        return slice_t.get_atm_call_id(nearest_strike_on_grid=nearest_strike_on_grid)

    def get_atm_put_id(self,
                       mat_date: pd.Timestamp = None,
                       slice_id: str = None,
                       nearest_strike_on_grid: NearestStrikeOnGrid = NearestStrikeOnGrid.MAX_OI
                       ) -> str:
        """Find the clean ATM put, using the nearest available strike on an asymmetric grid.

        Parameters
        ----------
        mat_date : pandas.Timestamp, optional
            Exact maturity time when no identifier is supplied.
        slice_id : str, optional
            Expiry identifier, taking precedence over the date.
        nearest_strike_on_grid : NearestStrikeOnGrid
            Grid selection rule, MAX_OI by default.

        Returns
        -------
        str or None
            Contract identifier, or None without a clean put.
        """
        if slice_id is None and mat_date is None:
            raise ValueError("provide slice_id or mat_date")
        if slice_id is None:
            slice_id = self.get_slice_id_for_mat_date(mat_date)
        slice_t = self.expiry_slices[slice_id]
        return slice_t.get_atm_put_id(nearest_strike_on_grid=nearest_strike_on_grid)

    def get_atm_vol(self,
                    mat_date: pd.Timestamp = None,
                    slice_id: str = None,
                    nearest_strike_on_grid: NearestStrikeOnGrid = NearestStrikeOnGrid.NEAREST
                    ) -> Optional[float]:
        """Return the mean of available ATM call and put mark IVs in decimal units.

        With two sides, ATM = (IV_call + IV_put) / 2. Use the available side
        when only one exists.

        Parameters
        ----------
        mat_date : pandas.Timestamp, optional
            Exact maturity time when no identifier is supplied.
        slice_id : str, optional
            Expiry identifier, taking precedence over the date.
        nearest_strike_on_grid : NearestStrikeOnGrid
            Grid selection rule, NEAREST by default.

        Returns
        -------
        float or None
            Decimal volatility or None when neither side is available.
        """
        atm_call_id = self.get_atm_call_id(mat_date=mat_date, slice_id=slice_id, nearest_strike_on_grid=nearest_strike_on_grid)
        atm_put_id = self.get_atm_put_id(mat_date=mat_date, slice_id=slice_id, nearest_strike_on_grid=nearest_strike_on_grid)

        call_vol = None  # only if both bid and ask are available
        if atm_call_id is not None:
            call = self.get_contract_data(contract=atm_call_id)
            call_vol = call[SliceColumn.MARK_IV]

        put_vol = None # only if both bid and ask are available
        if atm_put_id is not None:
            put = self.get_contract_data(contract=atm_put_id)
            put_vol = put[SliceColumn.MARK_IV]

        if call_vol is not None and put_vol is not None:
            atm_vol = np.nanmean(np.array([call_vol, put_vol]))
        else:
            if call_vol is not None:
                atm_vol = call_vol
            elif put_vol is not None:
                atm_vol = put_vol
            else:
                atm_vol = None

        return atm_vol

    def get_skew(self,
                 mat_date: pd.Timestamp = None,
                 slice_id: str = None,
                 nearest_strike_on_grid: NearestStrikeOnGrid = NearestStrikeOnGrid.NEAREST,
                 delta: float = 0.25
                 ) -> Optional[float]:
        """Return (IV_call(delta) - IV_put(-delta)) / ln(K_call / K_put).

        The selected mark IVs are decimals and K denotes strike. Equal strikes
        can give a non-finite result.

        Parameters
        ----------
        mat_date : pandas.Timestamp, optional
            Exact maturity time when no identifier is supplied.
        slice_id : str, optional
            Expiry identifier, taking precedence over the date.
        nearest_strike_on_grid : NearestStrikeOnGrid
            Delta grid rule, NEAREST by default.
        delta : float
            Absolute target delta, default 0.25.

        Returns
        -------
        float or None
            Decimal volatility per unit log-strike, or None if a leg is unavailable.
        """
        delta_call_id = self.get_call_delta_option_id(mat_date=mat_date, slice_id=slice_id, delta=delta, nearest_strike_on_grid=nearest_strike_on_grid)
        delta_put_id = self.get_put_delta_option_id(mat_date=mat_date, slice_id=slice_id, delta=-delta, nearest_strike_on_grid=nearest_strike_on_grid)

        call_vol = None  # only if both bid and ask are available
        if delta_call_id is not None:
            call = self.get_contract_data(contract=delta_call_id)
            call_vol = call[SliceColumn.MARK_IV]
            call_strike = call[SliceColumn.STRIKE]

        put_vol = None # only if both bid and ask are available
        if delta_put_id is not None:
            put = self.get_contract_data(contract=delta_put_id)
            put_vol = put[SliceColumn.MARK_IV]
            put_strike = put[SliceColumn.STRIKE]

        if call_vol is not None and put_vol is not None:
            delta_vol = (call_vol-put_vol) / np.log(call_strike/put_strike)
        else:
            delta_vol = None
        return delta_vol

    def get_put_delta_option_id(self,
                                mat_date: pd.Timestamp = None,
                                slice_id: str = None,
                                delta: float = -0.25,
                                nearest_strike_on_grid: NearestStrikeOnGrid = NearestStrikeOnGrid.MAX_OI
                                ) -> str:
        """Select a clean put by signed delta.

        Parameters
        ----------
        mat_date : pandas.Timestamp, optional
            Exact maturity time when no identifier is supplied.
        slice_id : str, optional
            Expiry identifier, taking precedence over the date.
        delta : float
            Target put delta, default -0.25.
        nearest_strike_on_grid : NearestStrikeOnGrid
            Grid selection rule, MAX_OI by default.

        Returns
        -------
        str or None
            Contract identifier, or None without a clean put.
        """
        if slice_id is None and mat_date is None:
            raise ValueError("provide slice_id or mat_date")
        if slice_id is None:
            slice_id = self.get_slice_id_for_mat_date(mat_date)
        return self.expiry_slices[slice_id].get_put_delta_option_id(delta=delta, nearest_strike_on_grid=nearest_strike_on_grid)

    def get_call_delta_option_id(self, mat_date: pd.Timestamp = None, slice_id: str = None, delta: float = 0.25,
                                 nearest_strike_on_grid: NearestStrikeOnGrid = NearestStrikeOnGrid.MAX_OI
                                 ) -> Optional[str]:
        """Select a clean call by signed delta.

        Parameters
        ----------
        mat_date : pandas.Timestamp, optional
            Exact maturity time when no identifier is supplied.
        slice_id : str, optional
            Expiry identifier, taking precedence over the date.
        delta : float
            Target call delta, default 0.25.
        nearest_strike_on_grid : NearestStrikeOnGrid
            Grid selection rule, MAX_OI by default.

        Returns
        -------
        str or None
            Contract identifier, or None without a clean call.
        """
        if slice_id is None and mat_date is None:
            raise ValueError("provide slice_id or mat_date")
        if slice_id is None:
            slice_id = self.get_slice_id_for_mat_date(mat_date)
        return self.expiry_slices[slice_id].get_call_delta_option_id(delta=delta, nearest_strike_on_grid=nearest_strike_on_grid)

    def get_contract_data(self, contract: str) -> pd.Series:
        """Look up a contract, keeping the last matching row if repeated.

        Parameters
        ----------
        contract : str
            Contract identifier in the chain index.

        Returns
        -------
        pandas.Series
            Contract data in SliceColumn units.
        """
        if not isinstance(contract, str):
            raise ValueError("contract")
        contract_data = self.options_df.loc[contract, :]

        # remove dublicates timestamps
        if isinstance(contract_data, pd.DataFrame):
            contract_data = contract_data.iloc[-1, :]

        return contract_data

    def get_contract_execution_price(self,
                                     contract: str,
                                     size: float,
                                     is_trade_at_bid_ask: bool = True,
                                     is_usd: bool = False,
                                     execution_price_type: Optional[ExecutionPriceType] = None
                                     ) -> Tuple[float, float]:
        """Price one contract and measure absolute slippage from its mark.

        Parameters
        ----------
        contract : str
            Contract identifier in the chain.
        size : float
            Signed quantity. Positive trades buy at the ask under BID_ASK.
        is_trade_at_bid_ask : bool
            Use BID_ASK by default, or MARK if false.
        is_usd : bool
            Multiply both results by the USD multiplier.
        execution_price_type : ExecutionPriceType, optional
            Overrides the flag. MID uses (bid + ask) / 2 when both are finite, else the mark.

        Returns
        -------
        tuple of float
            Price P and ``|P - mark|`` per unit in the quote currency or USD.
        """
        if execution_price_type is None:
            execution_price_type = ExecutionPriceType.BID_ASK if is_trade_at_bid_ask else ExecutionPriceType.MARK
        data = self.options_df.loc[[contract]]
        price = _select_execution_price(contract_data=data,
                                        execution_price_type=execution_price_type,
                                        num_contracts=size).iloc[0]
        slippage = np.abs(price - data[SliceColumn.MARK_PRICE].iloc[0])
        if is_usd:
            multiplier = data[SliceColumn.USD_MULTIPLIER].iloc[0]
            price *= multiplier
            slippage *= multiplier
        return price, slippage

    def generate_delta_vol_matrix(self,
                                  value_time: pd.Timestamp,
                                  days_map: Dict[str, int] = {'1w': 7, '1m': 30},
                                  deltas: List[float] = (-0.10, -0.25, 0.50, 0.25, 0.10),
                                  nearest_strike_on_grid: NearestStrikeOnGrid = NearestStrikeOnGrid.ABOVE,
                                  ) -> Optional[DeltaVolMatrix]:
        """Sample mark IV, contracts, strikes, deltas and forwards on a tenor-by-delta grid.

        Each target uses the first expiry on or after it, capped at the last expiry.
        A tenor requires at least as many clean joint rows with absolute delta
        of at least 0.1 as there are requested deltas.

        Parameters
        ----------
        value_time : pandas.Timestamp
            Origin for calendar offsets.
        days_map : dict of str to int
            Label and target days from the origin.
        deltas : sequence of float
            Signed targets, negative for puts and non-negative for calls.
        nearest_strike_on_grid : NearestStrikeOnGrid
            Delta selection rule, ABOVE by default.

        Returns
        -------
        DeltaVolMatrix or None
            Matrices with decimal IV, or None if no tenor qualifies.
        """
        strikes_matrix, option_ids_matrix, vols_matrix, deltas_matrix, underlying_prices_matrix = {}, {}, {}, {}, {}
        labels = {}
        for label, day in days_map.items():
            next_date = value_time + pd.DateOffset(days=day)   # if overlapping next date will be last avilable maturity
            slice_date = self.get_next_slice_after_date(mat_date=next_date)
            slice_t = self.expiry_slices[slice_date]

            df = slice_t.get_joint_slice(is_filtered=True, delta_bounds=(-0.1, 0.1))

            if len(df.index) >= len(deltas):  # filter out slices with no data
                labels[label] = pd.Series(label, name=next_date)
                vols, option_ids, strikes, strike_deltas, index_prices = [], [], [], [], []
                for delta in deltas:
                    if delta < 0.0:
                        strike = slice_t.get_put_delta_strike(delta=delta, nearest_strike_on_grid=nearest_strike_on_grid)
                        slice_df = slice_t.get_put_slice()
                    else:
                        strike = slice_t.get_call_delta_strike(delta=delta, nearest_strike_on_grid=nearest_strike_on_grid)
                        slice_df = slice_t.get_call_slice()
                    vols.append(slice_df.loc[strike, SliceColumn.MARK_IV])
                    option_ids.append(slice_df.loc[strike, SliceColumn.CONTRACT])
                    strikes.append(strike)
                    strike_deltas.append(slice_df.loc[strike, SliceColumn.DELTA])
                    index_prices.append(slice_df.loc[strike, SliceColumn.FORWARD_PRICE])

                vols_matrix[label] = pd.Series(vols, index=deltas, name=next_date)
                strikes_matrix[label] = pd.Series(strikes, index=deltas, name=next_date)
                option_ids_matrix[label] = pd.Series(option_ids, index=deltas, name=next_date)
                deltas_matrix[label] = pd.Series(strike_deltas, index=deltas, name=next_date)
                underlying_prices_matrix[label] = pd.Series(index_prices, index=deltas, name=next_date)
        vols_matrix = pd.DataFrame.from_dict(vols_matrix, orient='index')
        option_ids_matrix = pd.DataFrame.from_dict(option_ids_matrix, orient='index')
        strikes_matrix = pd.DataFrame.from_dict(strikes_matrix, orient='index')
        deltas_matrix = pd.DataFrame.from_dict(deltas_matrix, orient='index')
        underlying_prices_matrix = pd.DataFrame.from_dict(underlying_prices_matrix, orient='index')

        labels = pd.DataFrame.from_dict(labels, orient='index')
        if not labels.empty:
            labels = labels.rename({0: 'tenor'}, axis=1)
            labels['days'] = labels.iloc[:, 0].map(days_map)
            labels = labels.sort_values('days')

            delta_vol_matrix = DeltaVolMatrix(value_time=value_time,
                                              labels=labels,
                                              vols_matrix=vols_matrix,
                                              option_ids_matrix=option_ids_matrix,
                                              strikes_matrix=strikes_matrix,
                                              deltas_matrix=deltas_matrix,
                                              underlying_prices_matrix=underlying_prices_matrix)
        else:
            delta_vol_matrix = None
        return delta_vol_matrix

    def plot_total_oi_in_maturity(self,
                                  title: Optional[str] = None,
                                  is_usd: bool = True,
                                  ax: Optional[plt.Axes] = None,
                                  **kwargs: object
                                  ) -> None:
        """Plot stacked put and call open interest by expiry.

        For each side, sum ``OI_i`` in contracts or ``OI_i * F_i`` in USD,
        where F_i is the forward for contract i's expiry.

        Parameters
        ----------
        title : str, optional
            Chart title.
        is_usd : bool
            Multiply contract counts by the corresponding slice forward before summing.
        ax : matplotlib.axes.Axes, optional
            Destination axes.
        **kwargs : object
            Extra arguments for the QIS bar chart.
        """
        totals_by_mat = []
        for slice_id in self.expiry_slices.keys():
            eslice = self.expiry_slices[slice_id]
            df = eslice.get_slice_open_interest()
            if is_usd:
                df = df*eslice.forward
            totals_by_mat.append(df.sum(0).rename(slice_id))

        totals_by_mat = pd.concat(totals_by_mat, axis=1).T
        totals_by_mat_all = totals_by_mat.sum(axis=0)
        puts_total = totals_by_mat_all['P']
        calls_total = totals_by_mat_all['C']
        totals_by_mat = totals_by_mat.rename(
            {'P': f'Puts total = {puts_total:,.0f}', 'C': f'Calls total = {calls_total:,.0f}'},
            axis=1,
        )

        qis.plot_bars(totals_by_mat,
                  stacked=True,
                  yvar_format='{:,.0f}',
                  colors=['orangered', 'green'],
                  legend_loc='upper center',
                  title=title,
                  x_rotation=90,
                  ax=ax,
                  **kwargs)

    def plot_total_oi_in_strikes(self,
                                 title: Optional[str] = None,
                                 is_usd: bool = True,
                                 ax: Optional[plt.Axes] = None,
                                 **kwargs: object
                                 ) -> None:
        """Plot stacked put and call open interest by strike.

        For each side, sum ``OI_i`` in contracts or ``OI_i * F_i`` in USD,
        where F_i is the forward for contract i's expiry.

        Parameters
        ----------
        title : str, optional
            Chart title.
        is_usd : bool
            Multiply contract counts by the corresponding slice forward before summing.
        ax : matplotlib.axes.Axes, optional
            Destination axes.
        **kwargs : object
            Extra arguments for the QIS bar chart.
        """
        calls_by_strike = {}
        puts_by_strike = {}
        for slice_id in self.expiry_slices.keys():
            eslice = self.expiry_slices[slice_id]
            df = eslice.get_slice_open_interest()
            if is_usd:
                df = eslice.forward * df
            for idx, row in df.iterrows():
                if idx in calls_by_strike.keys():
                    calls_by_strike[idx] += row['C']
                    puts_by_strike[idx] += row['P']
                else:
                    calls_by_strike[idx] = row['C']
                    puts_by_strike[idx] = row['P']

        calls_by_strike = pd.Series(calls_by_strike, name='C')
        puts_by_strike = pd.Series(puts_by_strike, name='P')
        totals_by_strike = pd.concat([puts_by_strike, calls_by_strike], axis=1).sort_index()
        totals_by_mat_all = totals_by_strike.sum(axis=0)
        puts_total = totals_by_mat_all['P']
        calls_total = totals_by_mat_all['C']
        totals_by_strike = totals_by_strike.rename(
            {'P': f'Puts total = {puts_total:,.0f}', 'C': f'Calls total = {calls_total:,.0f}'},
            axis=1,
        )

        qis.plot_bars(totals_by_strike,
                      stacked=True,
                      yvar_format='{:,.0f}',
                      colors=['orangered', 'green'],
                      legend_loc='upper center',
                      title=title,
                      x_rotation=90,
                      ax=ax,
                      **kwargs)

    def save_joint_slices(self, file_name: str, local_path: str = "./") -> None:
        """Save the clean joint slice for each expiry through the QIS Feather writer.

        Parameters
        ----------
        file_name : str
            Output name passed to the writer.
        local_path : str
            Destination directory, defaulting to the current directory.
        """
        slice_dfs = {}
        for key, slite_t in self.expiry_slices.items():
            slice_dfs[key] = slite_t.get_joint_slice()
        qis.save_df_dict_to_feather(dfs=slice_dfs, file_name=file_name, local_path=local_path)


@dataclass
class DeltaVolMatrix:
    """
    collections of slices in time and delta
    """
    value_time: pd.Timestamp
    labels: pd.DataFrame  # day
    vols_matrix: pd.DataFrame
    option_ids_matrix: pd.DataFrame
    strikes_matrix: pd.DataFrame
    deltas_matrix: pd.DataFrame
    underlying_prices_matrix: pd.DataFrame

    def print(self):
        print(self.labels)
        print(self.vols_matrix)
        print(self.option_ids_matrix)
        print(self.strikes_matrix)
        print(self.deltas_matrix)
        print(self.underlying_prices_matrix)

    def get_melted_matrix(self,
                          mat_id: str = 'tenor',
                          is_tenor: bool = True,
                          is_add_tenor_to_delta_name: bool = True
                          ) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
        datas = {'vols': self.vols_matrix,
                 'options': self.option_ids_matrix,
                 'strikes': self.strikes_matrix,
                 'underlying_prices_matrix': self.underlying_prices_matrix}
        out = {}
        if is_tenor:
            xdata = self.labels[mat_id]
        else:
            xdata = pd.Series(self.labels.index, index=self.labels.index, name=mat_id)
        for key, df in datas.items():
            df1 = qis.melt_scatter_data_with_xdata(df=df,
                                                   xdata=xdata,
                                                   y_column=key,
                                                   hue_name='delta')
            if is_add_tenor_to_delta_name:
                df1.index = [f"{delta:0.2f}d_{day}" for day, delta in zip(df1[mat_id], df1['delta'])]
            else:
                df1.index = [f"{delta:0.2f}" for delta in df1['delta']]
            out[key] = df1
        return out['vols'], out['strikes'], out['options'], out['underlying_prices_matrix']

    def plot_vol_matrix_table(self, ax: plt.Subplot = None, **kwargs):

        # data_colors = put.compute_heatmap_colors(a=self.vols_matrix.to_numpy(), **kwargs)
        df = qis.df_to_str(df=self.vols_matrix, var_format='{:,.0%}')
        qis.plot_df_table(df=df,
                          first_column_width=None,
                          index_column_name='Tenor/\nDelta',
                          # data_colors=data_colors,
                          # heatmap_rows=[x for x in range(0, len(df.columns)-1)],
                          special_columns_colors=[(0, 'steelblue'), (int(len(df.columns)/2+1), 'lightblue')],
                          ax=ax,
                          **kwargs)

    def plot_vol_in_strike(self,
                           title: str = 'ETH implied vols at strikes for delta grid = {-0.10, -0.25, 0.50, 0.25, 0.10}',
                           ax: plt.Subplot = None,
                           **kwargs
                           ) -> None:
        vols, strikes, _, _ = self.get_melted_matrix(is_tenor=False)
        vols['strikes'] = strikes['strikes']
        vols['delta'] = vols['delta'].apply(lambda x: str(x))

        if ax is None:
            fig, ax = plt.subplots(1, 1, figsize=(12, 8))

        colors = qis.get_cmap_colors(n=len(vols['tenor'].unique()))
        sns.lineplot(data=vols, x='strikes', y='vols', hue='tenor', style='tenor', palette=colors, markers=False,
                     dashes=False, ax=ax)

        markers = qis.get_n_markers(n=len(vols['delta'].unique()))
        sns.scatterplot(data=vols, x="strikes", y="vols", hue="delta", style="delta", markers=markers, ax=ax)

        qis.set_ax_ticks_format(ax=ax, xvar_format='{:,.0f}', yvar_format='{:,.0%}', **kwargs)
        qis.set_title(ax=ax, title=title, **kwargs)

        qis.set_legend(ax=ax, **kwargs)

        h, l = ax.get_legend_handles_labels()
        this = len(h)
        n_tenor = len(self.deltas_matrix.index)
        n_deltas = len(self.deltas_matrix.columns)
        # l1 = ax.legend(h[:int(len(h) / 2)], l[:int(len(l) / 2)], loc='upper left', title='Option Tenor', fontsize=14)
        # l2 = ax.legend(h[int(len(h) / 2):], l[int(len(l) / 2):], loc='upper right', title='Deltas', ncol=5, fontsize=14)
        l1 = ax.legend(h[:n_tenor], l[:n_tenor], loc='upper left', title='Option Tenor', fontsize=14)
        l2 = ax.legend(h[n_tenor:], l[n_tenor:], loc='upper right', title='Deltas', ncol=5, fontsize=14)
        ax.add_artist(l1)   # we need this because the 2nd call to legend() erases the first


def find_idx_nearest_element(value: float,
                             a: np.ndarray,
                             weight: np.ndarray = None,
                             nearest_strike_on_grid: NearestStrikeOnGrid = NearestStrikeOnGrid.MAX_OI
                             ) -> int:
    """
    Select an element from a numeric grid.

    ``BELOW`` and ``ABOVE`` are strict when the grid has a value on the
    requested side. At the grid boundaries the nearest endpoint is returned.
    """
    idx_sorted = np.argsort(a)
    sorted_array = a[idx_sorted]
    if weight is not None:
        weight = weight[idx_sorted]

    if nearest_strike_on_grid == NearestStrikeOnGrid.BELOW:
        idx = np.searchsorted(sorted_array, value, side="left") - 1
        return idx_sorted[max(idx, 0)]

    if nearest_strike_on_grid == NearestStrikeOnGrid.ABOVE:
        idx = np.searchsorted(sorted_array, value, side="right")
        return idx_sorted[min(idx, len(a) - 1)]

    idx = np.searchsorted(sorted_array, value, side="left")
    if idx >= len(a):
        idx_nearest = idx_sorted[len(a)-1]
    elif idx == 0:
        idx_nearest = idx_sorted[0]
    else:
        if nearest_strike_on_grid == NearestStrikeOnGrid.MAX_OI and weight is not None:  # use biggest weight
            if weight[idx-1] > weight[idx]:
                idx_nearest = idx_sorted[idx-1]
            else:
                idx_nearest = idx_sorted[idx]

        else:  # use smallest distance
            if abs(value - sorted_array[idx-1]) < abs(value - sorted_array[idx]):
                idx_nearest = idx_sorted[idx-1]
            else:
                idx_nearest = idx_sorted[idx]
    return idx_nearest


def find_contract_from_strike_or_delta(chain: SlicesChain,
                                       slice_id: str,
                                       option_type: str,
                                       strike_selection: StrikeSelection,
                                       nearest_strike_on_grid: NearestStrikeOnGrid = None,
                                       given_delta: float = None
                                       ) -> str:
    """Select a contract at the forward or by signed delta.

    Parameters
    ----------
    chain : SlicesChain
        Observed chain.
    slice_id : str
        Expiry identifier.
    option_type : str
        P selects puts. Other values select calls.
    strike_selection : StrikeSelection
        ATM uses the forward and DELTA uses given_delta.
    nearest_strike_on_grid : NearestStrikeOnGrid, optional
        Grid rule. Passing None selects by distance.
    given_delta : float, optional
        Signed target for DELTA, negative for puts.

    Returns
    -------
    str or None
        Selected contract identifier, or None for a missing side.
    """
    if strike_selection == StrikeSelection.ATM:
        if option_type == 'P':
            contract = chain.get_atm_put_id(slice_id=slice_id, nearest_strike_on_grid=nearest_strike_on_grid)
        else:
            contract = chain.get_atm_call_id(slice_id=slice_id, nearest_strike_on_grid=nearest_strike_on_grid)
    elif strike_selection == StrikeSelection.DELTA:
        if option_type == 'P':
            contract = chain.get_put_delta_option_id(slice_id=slice_id, delta=given_delta,
                                                     nearest_strike_on_grid=nearest_strike_on_grid)
        else:
            contract = chain.get_call_delta_option_id(slice_id=slice_id, delta=given_delta,
                                                      nearest_strike_on_grid=nearest_strike_on_grid)
    else:
        raise ValueError(f"{option_type}")
    return contract


def get_flat_vol_expiry_slice(forward: float = 1750.0,
                              expiry_id: str = '1m',
                              expiry_time: pd.Timestamp = pd.Timestamp('2023-01-31 08:00:00+00:00'),
                              value_time: pd.Timestamp = pd.Timestamp('2023-01-01 08:00:00+00:00'),
                              strikes: np.ndarray = np.array([1500.0, 1750.0, 2000.0]),
                              flat_vol: float = 0.7,
                              discfactor: float = 1.0
                              ) -> ExpirySlice:

    ttm = compute_time_to_maturity(maturity_time=expiry_time, value_time=value_time)
    undelying_data = pd.Series({UnderlyingColumn.EXPIRY_ID: expiry_id,
                                UnderlyingColumn.VALUE_TIME: value_time,
                                UnderlyingColumn.EXPIRY: expiry_time,
                                UnderlyingColumn.FORWARD_PRICE: forward,
                                UnderlyingColumn.TTM: ttm})

    index = [f"P-{x:0.0f}" for x in strikes] + [f"C-{x:0.0f}" for x in strikes]
    optiontypes = np.concatenate((np.full(strikes.shape, 'P'), np.full(strikes.shape, 'C')))
    strikes = np.concatenate((strikes, strikes))
    vols = flat_vol*np.ones_like(strikes)

    options = pd.DataFrame(index=index)
    options[SliceColumn.CONTRACT] = index
    options[SliceColumn.STRIKE] = strikes
    options[SliceColumn.OPTION_TYPE] = optiontypes
    options[SliceColumn.MARK_IV] = vols
    options[SliceColumn.MARK_PRICE] = bsm.compute_bsm_vanilla_slice_prices(ttm=ttm,
                                                                           forward=forward,
                                                                           strikes=strikes,
                                                                           vols=vols,
                                                                           optiontypes=optiontypes,
                                                                           discfactor=discfactor)
    options[SliceColumn.USD_MULTIPLIER] = 1.0
    return ExpirySlice(undelying_data=undelying_data, options_df=options)


def _select_execution_price(contract_data: pd.DataFrame,
                            execution_price_type: ExecutionPriceType,
                            num_contracts: Optional[Union[float, pd.Series]] = None
                            ) -> pd.Series:
    """Select a price per unit in quote currency before charges.

    Parameters
    ----------
    contract_data : pandas.DataFrame
        Quotes aligned to the trade order.
    execution_price_type : ExecutionPriceType
        MARK, MID or BID_ASK.
    num_contracts : float or pandas.Series, optional
        Signed trade quantities required for BID_ASK.

    Returns
    -------
    pandas.Series
        Mark, finite midpoint (bid + ask) / 2 with mark fallback, or ask for buys and bid otherwise.
    """
    if not isinstance(execution_price_type, ExecutionPriceType):
        raise ValueError(f"invalid execution_price_type={execution_price_type!r}")
    if execution_price_type is ExecutionPriceType.MARK:
        return contract_data[SliceColumn.MARK_PRICE].rename(None)
    bid_price = contract_data[SliceColumn.BID_PRICE].to_numpy()
    ask_price = contract_data[SliceColumn.ASK_PRICE].to_numpy()
    if execution_price_type is ExecutionPriceType.MID:
        quoted = np.isfinite(bid_price) & np.isfinite(ask_price)
        price = np.where(quoted, 0.5 * (bid_price + ask_price), contract_data[SliceColumn.MARK_PRICE])
    else:
        if num_contracts is None:
            raise ValueError(f"BID_ASK requires signed quantities, got {num_contracts!r}")
        price = np.where(np.greater(num_contracts, 0.0), ask_price, bid_price)
    return pd.Series(price, index=contract_data.index)


def get_contract_execution_price(contract_data: pd.DataFrame,
                                 num_contracts: pd.Series,
                                 is_trade_at_bid_ask: Optional[bool] = None,
                                 traded_premium_charge: Optional[float] = None,
                                 execution_price_type: Optional[ExecutionPriceType] = None
                                 ) -> Tuple[pd.Series, pd.Series, pd.Series, pd.Series]:
    """Compute unit execution prices and absolute slippage from the mark.

    Parameters
    ----------
    contract_data : pandas.DataFrame
        Quotes and USD multipliers indexed by contract.
    num_contracts : pandas.Series
        Signed quantities indexed by contract, in the desired output order.
    is_trade_at_bid_ask : bool, optional
        Legacy flag. True selects BID_ASK and false selects MARK. If both selectors
        are supplied they must agree.
    traded_premium_charge : float, optional
        Fraction c applied after selection. Multiply by 1 + c for buys or 1 - c otherwise.
    execution_price_type : ExecutionPriceType, optional
        MARK by default. MID uses (bid + ask) / 2 for finite quotes and the mark
        otherwise. BID_ASK uses the ask for positive quantities and the bid otherwise.
        A missing trading side stays NaN.

    Returns
    -------
    tuple of pandas.Series
        Charged price P in quote units and USD, then ``|P - mark|`` in quote units
        and USD. Conversion multiplies by usd_multiplier, excluding contract size.
    """
    if not isinstance(contract_data, pd.DataFrame) or not isinstance(num_contracts, pd.Series):
        raise ValueError(f"expected a quote frame and quantity series, got {type(contract_data)!r}, {type(num_contracts)!r}")
    if is_trade_at_bid_ask is not None:
        if not isinstance(is_trade_at_bid_ask, (bool, np.bool_)):
            raise ValueError(f"invalid is_trade_at_bid_ask={is_trade_at_bid_ask!r}")
        legacy = ExecutionPriceType.BID_ASK if is_trade_at_bid_ask else ExecutionPriceType.MARK
        if execution_price_type is not None and execution_price_type is not legacy:
            raise ValueError(f"is_trade_at_bid_ask={is_trade_at_bid_ask!r} conflicts with "
                             f"execution_price_type={execution_price_type!r}")
        execution_price_type = legacy
    elif execution_price_type is None:
        execution_price_type = ExecutionPriceType.MARK

    contract_data = contract_data.loc[num_contracts.index, :]
    execution_price_coin = _select_execution_price(contract_data=contract_data,
                                                   execution_price_type=execution_price_type,
                                                   num_contracts=num_contracts)
    if traded_premium_charge is not None:
        execution_price_coin = pd.Series(np.where(num_contracts.to_numpy() > 0.0,
                                                  execution_price_coin * (1.0 + traded_premium_charge),
                                                  execution_price_coin * (1.0 - traded_premium_charge)),
                                         index=contract_data.index)

    slippage_coin = np.abs(execution_price_coin - contract_data[SliceColumn.MARK_PRICE])
    execution_price_usd = execution_price_coin * contract_data[SliceColumn.USD_MULTIPLIER]
    slippage_usd = slippage_coin * contract_data[SliceColumn.USD_MULTIPLIER]
    return execution_price_coin, execution_price_usd, slippage_coin, slippage_usd
