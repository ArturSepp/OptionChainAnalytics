
"""Point-in-time option-chain containers and reconstruction analytics."""

from typing import Any

from option_chain_analytics.conventions import (
    ExecutionPriceType,
    NearestStrikeOnGrid,
    StrikeSelection,
    compute_time_to_maturity,
    mat_to_timestamp,
)
from option_chain_analytics.data.loaders import DataSource, load_options_data, ts_data_loader_wrapper
from option_chain_analytics.data.fx_smile import FXSmileQuote, fx_smile_to_options_data
from option_chain_analytics.data.simulated import (
    generate_simulated_options_data,
    generate_simulated_options_history,
)
from option_chain_analytics.data.thetadata import (
    load_thetadata_eod_options_data,
    load_thetadata_eod_options_timeseries,
    map_thetadata_eod_options_data,
)
from option_chain_analytics.data.thetadata_cache import (
    build_thetadata_eod_cache,
    load_thetadata_eod_cache,
)
from option_chain_analytics.option_chain import (
    ExpirySlice,
    SliceColumn,
    SlicesChain,
    find_contract_from_strike_or_delta,
    get_contract_execution_price,
)
from option_chain_analytics.option_data import FuturesChainTs, OptionsDataDFs
from option_chain_analytics.reconstruction import (
    compute_atm_vol_skew_timeseries,
    create_chain_at_time,
    create_chain_timeseries,
)
from option_chain_analytics.diagnostics import (
    QuoteDiagnosticConfig,
    QuoteDiagnosticReport,
    diagnose_quotes,
    diagnose_parity,
    reconstruct_with_diagnostics,
)
from option_chain_analytics.utils.portfolio_payoff import (
    compute_option_portfolio_dt,
    compute_portfolio_payoff,
)
from option_chain_analytics.utils.roll_maturities import (
    RollMaturitySelection,
    generate_roll_maturities,
    get_roll_maturity_slices_at_value_time,
)
from option_chain_analytics.visuals.chain_report import run_chain_report
from option_chain_analytics.visuals.slices import plot_slice_open_interest, plot_slice_vols
from option_chain_analytics.visuals.diagnostics import plot_quote_diagnostics

_HISTORY = (
    'build_deribit_history_cache',
    'download_deribit_history',
    'load_local_deribit_history',
    'reconstruct_deribit_history',
)


def __getattr__(name: str) -> Any:
    """Resolve Deribit operations only when explicitly requested."""
    if name == 'fetch_deribit_options_snapshot':
        from .data.deribit import fetch_deribit_options_snapshot

        return fetch_deribit_options_snapshot
    if name in _HISTORY:
        from . import deribit_history

        return getattr(deribit_history, name)
    raise AttributeError(f'module {__name__!r} has no attribute {name!r}')


__all__ = [
    *_HISTORY,
    'fetch_deribit_options_snapshot',
    'DataSource',
    'ExecutionPriceType',
    'ExpirySlice',
    'FXSmileQuote',
    'FuturesChainTs',
    'NearestStrikeOnGrid',
    'OptionsDataDFs',
    'QuoteDiagnosticConfig',
    'QuoteDiagnosticReport',
    'SliceColumn',
    'SlicesChain',
    'StrikeSelection',
    'compute_atm_vol_skew_timeseries',
    'compute_option_portfolio_dt',
    'compute_portfolio_payoff',
    'compute_time_to_maturity',
    'build_thetadata_eod_cache',
    'create_chain_at_time',
    'create_chain_timeseries',
    'diagnose_quotes',
    'diagnose_parity',
    'reconstruct_with_diagnostics',
    'plot_quote_diagnostics',
    'generate_simulated_options_data',
    'generate_simulated_options_history',
    'fx_smile_to_options_data',
    'find_contract_from_strike_or_delta',
    'get_contract_execution_price',
    'RollMaturitySelection',
    'generate_roll_maturities',
    'get_roll_maturity_slices_at_value_time',
    'load_options_data',
    'load_thetadata_eod_options_data',
    'load_thetadata_eod_cache',
    'load_thetadata_eod_options_timeseries',
    'map_thetadata_eod_options_data',
    'mat_to_timestamp',
    'plot_slice_open_interest',
    'plot_slice_vols',
    'run_chain_report',
    'ts_data_loader_wrapper',
]
