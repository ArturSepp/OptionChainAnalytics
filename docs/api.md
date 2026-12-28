---
myst:
  html_meta:
    description: >-
      Look up option-chain-analytics inputs, point-in-time reconstruction, chain queries, maturity rolls, quote diagnostics and reports.
---

# Python API reference

*Author: [Artur Sepp](https://github.com/ArturSepp) / First recorded: [2026-12-26](https://github.com/ArturSepp/OptionChainAnalytics/commit/aa8382fb1471ebd076b667f4fc69b68f17b2bf83)*

Implemented in [option-chain-analytics](https://github.com/ArturSepp/OptionChainAnalytics).
Software citation: [CITATION.cff](https://github.com/ArturSepp/OptionChainAnalytics/blob/main/CITATION.cff).

Import these names from `option_chain_analytics` using the alias `oca`.
The [core API list](https://github.com/ArturSepp/OptionChainAnalytics/blob/main/src/option_chain_analytics/api.py)
groups them by task. Start with the [offline example](first_success.md) for a working chain.

From 6.3.0, the root exports `load_options_data`, `generate_simulated_options_history`,
`compute_atm_vol_skew_timeseries`, `ExecutionPriceType`, `find_contract_from_strike_or_delta`
and the three roll helpers. Check the installed version before using them.

## Load option data

From 6.4.0, `fetch_deribit_options_snapshot` returns a live BTC or ETH chain. See
[Deribit conventions](data_sources.md#deribit-conventions) for the observation clock and model fields.

[Choose a source](data_sources.md) and check the [panel schema](schema.md).
[Load option data source](https://github.com/ArturSepp/OptionChainAnalytics/blob/main/src/option_chain_analytics/data/loaders.py)

```{eval-rst}
.. currentmodule:: option_chain_analytics

.. autoclass:: OptionsDataDFs
   :members:
   :member-order: bysource
   :inherited-members:

.. autoclass:: SliceColumn

.. autoclass:: DataSource

.. autofunction:: load_options_data

.. autofunction:: ts_data_loader_wrapper

.. autofunction:: generate_simulated_options_data

.. autofunction:: generate_simulated_options_history

.. autofunction:: load_thetadata_eod_cache

.. autofunction:: build_thetadata_eod_cache

.. autofunction:: load_thetadata_eod_options_timeseries

.. autoclass:: FXSmileQuote

.. autofunction:: fx_smile_to_options_data

.. autofunction:: reconstruct_deribit_history

.. autofunction:: fetch_deribit_options_snapshot
```

## Reconstruct a chain

[Select observation times](point_in_time.md) before choosing an expiry.
[Reconstruct a chain source](https://github.com/ArturSepp/OptionChainAnalytics/blob/main/src/option_chain_analytics/reconstruction.py)

```{eval-rst}
.. currentmodule:: option_chain_analytics

.. autofunction:: create_chain_at_time

.. autofunction:: create_chain_timeseries

.. autoclass:: SlicesChain
   :members:
   :member-order: bysource

.. autoclass:: ExpirySlice
   :members:
   :member-order: bysource
```

## Query prices, volatility and skew

See the [strike rules and worked examples](queries.md).
[Query prices, volatility and skew source](https://github.com/ArturSepp/OptionChainAnalytics/blob/main/src/option_chain_analytics/option_chain.py)

```{eval-rst}
.. currentmodule:: option_chain_analytics

.. autofunction:: compute_atm_vol_skew_timeseries

.. autoclass:: NearestStrikeOnGrid

.. autoclass:: StrikeSelection

.. autofunction:: find_contract_from_strike_or_delta

.. autofunction:: get_contract_execution_price

.. autoclass:: ExecutionPriceType

.. autofunction:: compute_time_to_maturity

.. autofunction:: mat_to_timestamp
```

## Select roll maturities

Match calendar targets to available expiry identifiers.
[Select roll maturities source](https://github.com/ArturSepp/OptionChainAnalytics/blob/main/src/option_chain_analytics/utils/roll_maturities.py)

```{eval-rst}
.. currentmodule:: option_chain_analytics

.. autoclass:: RollMaturitySelection

.. autofunction:: generate_roll_maturities

.. autofunction:: get_roll_maturity_slices_at_value_time
```

## Diagnose quotes and parity

Use [quote diagnostics](quote_diagnostics.md) to retain evidence about each input row.
[Diagnose quotes and parity source](https://github.com/ArturSepp/OptionChainAnalytics/blob/main/src/option_chain_analytics/diagnostics/quotes.py)

```{eval-rst}
.. currentmodule:: option_chain_analytics

.. autoclass:: QuoteDiagnosticConfig

.. autoclass:: QuoteDiagnosticReport

.. autofunction:: diagnose_quotes

.. autofunction:: diagnose_parity

.. autofunction:: reconstruct_with_diagnostics
```

## Plot and report

Inspect the chain and evaluate option positions on a price grid.
[Plot and report source](https://github.com/ArturSepp/OptionChainAnalytics/blob/main/src/option_chain_analytics/visuals/chain_report.py)

```{eval-rst}
.. currentmodule:: option_chain_analytics

.. autofunction:: run_chain_report

.. autofunction:: plot_slice_vols

.. autofunction:: plot_slice_open_interest

.. autofunction:: compute_portfolio_payoff

.. autofunction:: compute_option_portfolio_dt
```
