# Option data adapters

*Author: [Artur Sepp](https://github.com/ArturSepp) / First recorded: [2026-12-26](https://github.com/ArturSepp/OptionChainAnalytics/commit/14251d20960f4c230ea8a8cbec3f6846d9cd06a7)*

Implemented in [option-chain-analytics](https://github.com/ArturSepp/OptionChainAnalytics).
Software citation: [CITATION.cff](https://github.com/ArturSepp/OptionChainAnalytics/blob/main/CITATION.cff).

From 6.3.0, use `oca.load_options_data` with a `DataSource` to obtain an
`OptionsDataDFs` panel. Import the package as `import option_chain_analytics as oca`.
A payload below is a dictionary containing `chain_ts`, `spot_data` and `ticker`.
A panel is an `OptionsDataDFs` instance. See the [data catalogue](../../../docs/data_sources.md)
for paths, access requirements and conventions.

## Inputs and outputs

Extras refer to the optional installation groups. The `cboe` extra supplies
PyArrow for Feather and Parquet across providers. Access columns describe the
operation in the row. Acquisition and local replay have different requirements.

| Module | Extra | Credentials | Network | Return type | Spot source | Forward source | Price units | Timestamp |
|---|---|---|---|---|---|---|---|---|
| [`simulated.py`](simulated.py) | Core | None | No | Panel | Supplied or deterministic | Spot with rate and dividend carry | Per underlying unit | UTC, naive inputs treated as UTC |
| [`cboe.py`](cboe.py) | `cboe` | None for files | No | Payload | Supplied or missing, optional display proxy | Call-put parity | Index points | 16:00 New York to UTC |
| [`tardis.py`](tardis.py) | `cboe` for Arrow files | None for files | No | Payload | Perpetual archive, exact index for daily cache | Expiry underlying price | BTC or ETH | Hourly UTC or exact daily cut, default 08:00 UTC |
| [`deribit.py`](deribit.py) | `cboe` for files, `deribit` for fetch | None | Public fetch only | Local payload or `fetch_deribit_options_snapshot` panel from 6.4.0 | Perpetual archive or live index | Expiry underlying price | BTC or ETH | Live panel at UTC receipt, separate summary creation time |
| [`deribit_history`](deribit_history/) | Core for reconstruction, `deribit` for download | None | Explicit download only | DeribitHistory | Hourly market index | Entry input, then earlier trade basis | BTC or ETH | Hourly UTC, prints strictly earlier |
| [`thetadata.py`](thetadata.py) | `thetadata` for fetch | Entitled client for fetch | Fetch only | Payload | Stock report at or before option report | Parity, SOFR discount by default | USD per share | Actual report time in UTC |
| [`thetadata_cache.py`](thetadata_cache.py) | `cboe` plus `thetadata` for acquisition | Entitled client to fetch | Build only | Path on build, panel on read | Aligned stock or explicitly unavailable | Cached parity fit | USD per share | UTC report times, monthly files |
| [`thetadata_sync.py`](thetadata_sync.py) | Core for validation | None for supplied frames | No | Quote frame and status dictionary | Same-session stock midpoint | None fitted | USD per share | New York cutoff and individual updates in UTC |
| [`fx_smile.py`](fx_smile.py) | Core | None | No | Panel | Supplied FX spot | Supplied outright | Quote currency per base unit | Aware inputs to UTC |
| [`occ_xlf.py`](occ_xlf.py) | Core | None | No | Contract ID or exercise value | Supplied XLF and XLRE prices | None | USD per contract for exercise | US session dates |
| [`bloomberg.py`](bloomberg.py) | `bloomberg` for diagnostic | Bloomberg Desktop | Diagnostic fetch only | No option panel | None | None | BVOL surface, no premiums | Source dates |

## Shared helpers

- [`loaders.py`](loaders.py) dispatches to provider loaders. Existing callers can use
  `ts_data_loader_wrapper` to obtain the payload.
- [`cache.py`](cache.py) defines shared Arrow types, UTC timestamps and cache metadata.
  Each provider defines its own quote and pricing conventions.

Read the [schema](../../../docs/schema.md) before converting premiums to USD.
For inverse options the multiplier is the expiry forward. Contract size is separate.
The [Deribit history guide](../../../docs/deribit_history.md) explains how estimated
marks retain their source times. [FX smile marks](../../../docs/data_sources.md#fx-broker-smiles)
come from broker quotes and have no observed bid or ask.
