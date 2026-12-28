"""Documented package-root names, grouped by the task they perform."""

from typing import Dict, Tuple

CORE_API: Dict[str, Tuple[str, ...]] = {
    'load': (
        'OptionsDataDFs',
        'SliceColumn',
        'DataSource',
        'load_options_data',
        'ts_data_loader_wrapper',
        'generate_simulated_options_data',
        'generate_simulated_options_history',
        'load_thetadata_eod_cache',
        'build_thetadata_eod_cache',
        'load_thetadata_eod_options_timeseries',
        'FXSmileQuote',
        'fx_smile_to_options_data',
        'reconstruct_deribit_history',
        'fetch_deribit_options_snapshot',
    ),
    'reconstruct': (
        'create_chain_at_time',
        'create_chain_timeseries',
        'SlicesChain',
        'ExpirySlice',
    ),
    'query': (
        'compute_atm_vol_skew_timeseries',
        'NearestStrikeOnGrid',
        'StrikeSelection',
        'find_contract_from_strike_or_delta',
        'get_contract_execution_price',
        'ExecutionPriceType',
        'compute_time_to_maturity',
        'mat_to_timestamp',
    ),
    'roll': (
        'RollMaturitySelection',
        'generate_roll_maturities',
        'get_roll_maturity_slices_at_value_time',
    ),
    'diagnose': (
        'QuoteDiagnosticConfig',
        'QuoteDiagnosticReport',
        'diagnose_quotes',
        'diagnose_parity',
        'reconstruct_with_diagnostics',
    ),
    'report': (
        'run_chain_report',
        'plot_slice_vols',
        'plot_slice_open_interest',
        'compute_portfolio_payoff',
        'compute_option_portfolio_dt',
    ),
}
