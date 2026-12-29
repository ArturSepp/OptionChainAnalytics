# Changelog

All notable public changes to OptionChainAnalytics are recorded here.

## [Unreleased]

## [6.4.0] - 2026-12-28

For Deribit BTC options, `contract_size` changes from 0.1 to 1.0 in the live parser,
history reconstruction and local archive loader. The history loader rejects cache
generations built before 6.4.0. Rebuild them before loading Deribit history.
`load_local_tardis_contract_ts_data` and `load_local_tardis_eod_options_data` also
return 1.0 for BTC options. Existing Tardis files and caches remain valid.

### Added

- `fetch_deribit_options_snapshot` returns a live BTC or ETH chain from three public requests with modelled bid and ask IV and Greeks.

### Changed

- `parse_deribit_options_data`, `reconstruct_deribit_history`, `load_local_deribit_contract_ts_data`,
  `load_local_tardis_contract_ts_data` and `load_local_tardis_eod_options_data` now return
  `contract_size=1.0` for BTC and ETH options wherever the column is present. Rebuild earlier
  Deribit history cache generations because their unit settings are incompatible.
  Tardis files and caches remain valid.

## [6.3.0] - 2026-12-26

`ExpirySlice.get_mid_bid_ask` returns the midpoint when both quotes are finite, scaled to USD.
Beyond the final expiry, `SlicesChain.get_next_slice_after_date` returns the last slice identifier.
`get_contract_execution_price` accepts `execution_price_type` and now defaults
`is_trade_at_bid_ask` to `None`. Omitting both selects the mark.
`ExpirySlice(is_force_all_columns_data=True)` checks for required columns.
`compute_days_to_maturity` has been removed. Default provider paths use the platform separator.
`ChainTs.get_spot_and_perp_price` returns the two prices at the requested time,
and empty call, put and joint slices no longer print messages.

- Require QIS 6.4.1 or later for skewness and kurtosis calculations with single-precision prices.

- Require Docutils 0.23.1 or later to address CVE-2026-144963 and CVE-2026-144966.
  Documentation builds use Python 3.13. Runtime Python support is unchanged.

### Added

- Plan contiguous four-week Deribit downloads with `HistoryRequest.hourly_windows`.
  The `option_candles` route archives hourly BTC and ETH inverse option OHLC and volume separately from trades.

- Group the documented root exports by task in `option_chain_analytics.api.CORE_API`.
- Compute rolled ATM volatility and skew with `compute_atm_vol_skew_timeseries`.
  This supersedes the 5.0.0 removal of `generate_atm_vols_skew`. The separate
  `generate_vol_delta_ts` workflow stays downstream.
- Load a provider panel with `load_options_data` or create a deterministic daily panel with
  `generate_simulated_options_history`.
- Import `RollMaturitySelection`, `generate_roll_maturities`,
  `get_roll_maturity_slices_at_value_time` and `find_contract_from_strike_or_delta` at the package root.
- Select a quote with `ExecutionPriceType.MARK`, `MID` or `BID_ASK`.

### Changed

- `get_contract_execution_price` takes `execution_price_type`. The legacy flag defaults to
  `None` and omitting both selects the mark. Explicit selectors must agree.
- `SlicesChain.get_contract_execution_price` accepts the same policy as an override
  and still defaults to the trading side.

### Fixed

- `ChainTs.get_ewm_vol` annualises hourly volatility, refreshes it when the span changes and rejects times before the first observation.
- `SlicesChain.plot_total_oi_in_maturity` and `SlicesChain.plot_total_oi_in_strikes` read put and call totals by label on pandas 3.
- `test_provider_defaults_derive_from_central_resource_path` and `test_normalized_cache_defaults_use_the_central_cache_path` check provider paths with `os.sep`.
- `ExpirySlice.get_mid_bid_ask` returns the midpoint times the USD multiplier when both
  quotes are finite and uses the mark otherwise.
- `ChainTs.get_time_slice` and `ExpirySlice` use `np.isin` on current NumPy.
  Strict slices check for missing required columns and allow extra columns.
- CBOE, Tardis and Deribit default directories end in the platform separator.
- `SlicesChain.get_next_slice_after_date` returns the last identifier beyond the final
  expiry and raises `ValueError` for an empty chain.
- `ChainTs.get_spot_and_perp_price` returns both prices at the requested time.
- `ExpirySlice.get_call_slice`, `get_put_slice` and `get_joint_slice` return empty
  frames silently.

### Removed

- `conventions.compute_days_to_maturity` returned years. Use `compute_time_to_maturity` for years.

## [6.2.0] - 2026-12-21

### Added

- Estimate BTC and ETH inverse option marks from earlier trades with `reconstruct_deribit_history`.
  The result includes both legs, pricing inputs, trade provenance and a separate hourly market panel.
- Archive bounded public queries with `download_deribit_history`. Build verified Parquet generations
  with `build_deribit_history_cache` and read them offline with `load_local_deribit_history`.
- The `option_chain_analytics.deribit_history` module exposes `HistoryRequest`, `HistoryInputs`,
  `DeribitHistory`, `read_history_inputs`, `load_deribit_responses` and the `HistoryError`,
  `ArchiveError`, `CoverageError` and `ProviderError` exceptions. See the [offline example](examples/deribit_history.py).

### Changed

- Require Python 3.11.5 or newer so dependency updates can resolve QIS 6.1 and later.

## [6.1.1.post1] - 2026-12-21

### Fixed

- Link directly to the [documentation](https://optionchainanalytics.readthedocs.io/en/latest/) from PyPI.
  This post-release leaves the public API, calculations and dependencies unchanged.

## [6.1.1] - 2026-11-28

### Fixed

- Require `vanilla-option-pricers>=2.1.0` for the Black delta-to-strike and
  premium accuracy used by FX smile reconstruction.
- Make the offline Bloomberg snapshot regression independent of pandas row order.

## [6.1.0] - 2026-11-25

### Added

- `FXSmileQuote` and `fx_smile_to_options_data` reconstruct five mid-IV pillars
  from ATM, 10- and 25-delta risk reversals and broker market strangles. Each
  row preserves the quote convention, source and original broker inputs.
- The Bloomberg example retrieves and replays private EUR/USD broker mids.
- Added repository examples for synchronized ThetaData ETF stock and option quotes
  and raw HYG and GLD acquisition with local provenance records.
- Added the `xlf_contract_at_session` and `xlf1_intrinsic_value` helpers for the
  2016 XLF contract adjustment.

### Changed

- Reconstructed expiry slices preserve observed spot alongside the forward.
- `load_thetadata_eod_cache` accepts quote-only caches that explicitly declare spot
  unavailable in their manifest.

## [6.0.2] - 2026-11-06

### Fixed

- `diagnose_quotes` requires finite, strictly positive bid and ask prices for valid
  two-sided quotes. Zero sides remain in the original evidence, but no longer inflate
  two-sided, locked-market or paired-strike coverage, spread statistics, or parity refits.
  One-sided counts reflect exactly one available positive side; positive locked quotes
  remain valid, and missing IV remains separate from price availability.

## [6.0.1] - 2026-10-31

### Fixed

- Generate canonical documentation sitemaps for the root, stable and numbered
  channels, and preserve unchanged pages' canonical URLs during incremental builds.

### Changed

- Add verified author, source-date and software-citation links to reader documentation.
- Refresh locked dependencies and CI tooling, and align OSS checks with Ruff 0.17.2.
  Declared dependency requirements, public analytics APIs, data conventions and
  numerical results are unchanged from 6.0.0.
- Pin the public SVM consumer check to released 2.6.1, whose locked environment meets
  OCA's existing Pillow security floor.
- Pin the released first-success instructions to 6.0.1 and its matching immutable script,
  while retaining the previously verified 5.3.0 support floor.

## [6.0.0] - 2026-10-22

### Changed

- Raise the Python requirement to 3.11 so all supported environments can
  use Pillow 13's security fixes; move the CI matrix and dependency-floor checks to
  Python 3.11–3.14. Python 3.10 users must remain on the 5.3.x release line.
- Document the verified released synthetic first-use workflow and bounded contributor starter tasks; preserve each documentation channel's canonical URL.

### Fixed

- Update locked Pillow to 13.0.0 and Certifi to 2026.10.19 to resolve the reported
  image-decoder and certificate-bundle vulnerabilities. Retain those transitive
  security floors in uv's resolver constraints and lockfile regression checks.
  Published dependency metadata also enforces Pillow's minimum for core installs
  and Certifi's minimum for the Deribit, ThetaData, documentation and all-extras installs.

### Added

- Added a repository-only parity attribution/recoverability example with immutable
  selected-source evidence, exact-inventory recomputation and an optional coherent
  original-forward comparison. Asynchronous legs and pair-local passes cannot qualify
  a common-forward surface; original records, splits and package defaults are retained.
- Added a repository-only retrospective event-freshness/asynchrony example with
  calibration-only policy fitting, immutable row/group evidence and selected-source
  qualification. Original snapshot/receive-time uncertainty and exact-time parity
  remain explicit; no reconstruction defaults or public package APIs change.

## [5.3.0] - 2026-10-14

### Added

- Added `QuoteDiagnosticConfig`, `QuoteDiagnosticReport` and `diagnose_quotes` for
  immutable quote validity, timing, liquidity and coverage evidence with explicit units.
- Added `diagnose_parity` for synchronized bid/ask parity intervals, declared-forward
  residuals and optional existing robust inference with conditioning and rate-anchor evidence.
- Added `reconstruct_with_diagnostics` to preserve source-row identity and reconcile
  duplicates and reconstruction exclusions without changing canonical frames or selection defaults.
- Added `plot_quote_diagnostics`, the offline `examples/quote_diagnostics.py` workflow
  and a quote-diagnostics guide. Diagnostics do not automatically filter or repair observations.
- Expanded the quote-diagnostics guide with discounted bounds, timestamp availability,
  serialized SVM handoff, unavailable-evidence semantics and empirical quote-error limits.

### Fixed

- `diagnose_quotes` discounts its zero-volatility intrinsic lower bound exactly once.
  This prevents valid discounted premiums being rejected at positive rates and
  below-bound premiums being accepted when the discount factor exceeds one.
- CBOE cache metadata now labels unchanged premiums as `index_points`, with USD multiplier 1
  and contract size 100 kept separate. The reader accepts the known schema-3 `usd_per_contract`
  mislabel while preserving policy and fingerprint validation. Documented expiry clocks now
  match the existing SPXW/VIX mapping; numerical values and private caches are unchanged.
- `create_chain_at_time` uses its unweighted forward fallback when an expiry's
  open interest is entirely zero or missing, instead of reconstructing a zero forward.
  Weighted aggregation with nonzero weights and observation-time selection are unchanged.
- `diagnose_parity` reads immutable report metadata once per invocation, avoiding
  repeated full-report deserialization for each strike pair on large historical chains.
  Parity calculations, timestamp eligibility and report contents are unchanged.

## [5.2.2] - 2026-10-07

### Added

- Added a meta description to every documentation page, so search results show a summary of
  the page rather than text the search engine picks. No signature or computed value changes.

### Fixed

- Titled documentation pages other than the homepage `<page title> - option-chain-analytics`
  instead of ending every title with the full site title, which search results cut off.

- Made documentation pages built for the `stable` version name their `latest` address as
  canonical, so search engines no longer see each page twice. Numbered versions keep their own
  address, and the homepage names the site root rather than `index.html`. No signature or
  computed value changes.

## [5.2.1] - 2026-09-08

### Added

- Added explicit stack dependency and optional-import boundary checks, including
  isolated maintainer adapters, plus a fresh Python 3.10 lowest-direct dependency CI lane.

- Added tag-driven PyPI Trusted Publishing with release-identity and distribution
  validation; creating a GitHub Release remains optional.

- Added a lowest-dependency CI variant for the optional `bloomberg` extra, with
  core-import isolation checks that do not require live Bloomberg access.

### Changed

- Aligned package summaries, software citations, README navigation, and documentation
  landing pages with the canonical package identity and Read the Docs documentation.

- Pointed package documentation metadata to the Read the Docs root and replaced
  the legacy GitHub Pages documentation build with redirects.

## [5.2.0] - 2026-08-24

### Added

- `ChainTs.load_price_data` returns a selected and optionally resampled underlying series from
  the `spot_data` panel linked to the same option-chain history.

### Removed

- Retired the contributor-facing `dev` extra in favor of PEP 735 dependency groups:
  `test` for pytest and Python 3.10 TOML support, and `lint` for Ruff. The user-facing
  provider, documentation, and aggregate extras remain available.

## [5.1.0] - 2026-08-22

### Changed

- Component development diagnostics now live beside their owning modules in source-only
  `run_local/*_run.py` namespace folders and use the `Locals` / `run_local(local=...)` contract.
- Runnable examples use the same dispatcher names while remaining broader repository workflows;
  automated pytest modules remain centralized under `tests/`.
- Wheel and source-distribution verification reject development runners.

## [5.0.0] - 2026-08-20

### Added

- `create_chain_at_time` is the canonical exact/previous point-in-time reconstruction function.
- `option_chain_analytics.option_data`, `.conventions`, and `.reconstruction` provide explicit
  homes for normalized containers, shared conventions, and chain reconstruction.
- `examples/build_thetadata_eod_cache.py` now exposes `create_thetadata_options_data`, which builds
  or resumes monthly ThetaData partitions and returns the complete history as one `OptionsDataDFs`.

### Changed

- `create_chain_timeseries` now accepts the clearly named `options_data` input and delegates each
  scheduled observation to `create_chain_at_time` without changing the no-look-ahead policy.
- Provider-independent call-put parity forward/discount inference moved from the one-file
  `fitters` package to `option_chain_analytics.utils.forward_discount`.
- Provider loading is split by responsibility across `data.cache`, `data.cboe`, `data.tardis`,
  `data.deribit`, and `data.loaders`; package-root `DataSource` and `ts_data_loader_wrapper` remain
  unchanged.
- The provider modules now document their data ownership, timestamp, quote-unit, cache, and
  optional-dependency boundaries in detail. The README includes an installed-package ThetaData
  workflow from resumable cache construction through rolling ATM/skew plots and an exact-date
  multi-expiry chain report.
- All tracked runnable examples now use the maintainer-standard `LocalTests` enum and
  `run_local_test(local_test=...)` dispatcher entry point.
- Normalized CBOE, Tardis EOD, and ThetaData caches now resolve through `OCA_CACHE_PATH`, defaulting
  to the ignored repository `resources/` directory. `OCA_DATA_PATH` remains the separate root for
  raw provider archives, while custom CBOE/Tardis directories retain co-located caches.
- The root and examples READMEs now provide the authoritative six-example inventory, including
  each workflow's data prerequisite, network behavior, output, and cache-first command sequence.

### Fixed

- ATM call/put and volatility queries now fall back to the nearest valid quote on each option side
  when a provider reports asymmetric strike grids, avoiding failures in otherwise valid ThetaData
  histories.

### Removed

- Removed the canonical and historical compatibility module paths named `chain_loader_from_ts.py`,
  `chain_ts.py`, and `config.py`.
- Removed `create_chain_from_from_options_dfs` and its doubled-`from` public name.
- Removed the research helpers `generate_atm_vols_skew` and `generate_vol_delta_ts`; rolled
  empirical analytics now live in their downstream SVM examples and SigmaStrats research code.
- Removed the CCXT exchange adapter and integration surface; exchange-specific spot and funding
  retrieval now belongs to downstream research applications rather than OCA.
- Removed the maintainer-only combined local-cache CLI from tracked public examples; the ignored
  `prop/` copy remains available for private CBOE and Tardis archives.
- Removed the now-empty `option_chain_analytics.fitters` module path without a compatibility shim.
- Removed the monolithic `option_chain_analytics.ts_loaders` module path; provider-specific imports
  now use their owning `option_chain_analytics.data` modules.
- Removed the legacy approximate LogSV smile fitter and its embedded OCA report/demo module after
  migrating the provider-independent analytics to `stochvolmodels.fitters` and updating
  SigmaStrats to import the synthetic grid-price helper from SVM.
- Removed obsolete Bloomberg-surface, legacy crypto-volatility/funding, option-portfolio bump, and
  duplicate CBOE-cache examples. The retained examples now use deterministic data, standardized
  local caches, or explicit provider access.

## [4.0.0] - 2026-08-19

### Added

- `build_thetadata_eod_cache` and `load_thetadata_eod_cache` provide resumable monthly ThetaData
  EOD Parquet partitions in OCA's canonical schema, including bounded report-date loading for
  research workflows.
- ThetaData EOD loaders now retrieve the provider's `SOFR` history by default and use the latest
  point-in-time rate as a flat continuously compounded discount anchor. Pass `rate_symbol=None`
  to retain parity-only estimation, or select another supported ThetaData rate symbol.
- `DataSource.TARDIS_EOD_LOCAL`, `build_local_tardis_eod_options_cache`, and
  `load_local_tardis_eod_options_data` provide exact 08:00 UTC BTC/ETH daily caches from local
  hourly Tardis archives, including exact-time Deribit index prices and source fingerprints.
- `examples/build_local_options_caches.py` builds SPX, VIX, BTC, and ETH caches in one command.
- `DataSource.THETADATA_EOD`, `load_thetadata_eod_options_data`,
  `load_thetadata_eod_options_timeseries`, and `map_thetadata_eod_options_data` provide point-in-time
  normalization of ThetaData national EOD equity and ETF option reports.
- The optional `thetadata` integration extra and a credential-free deterministic example provide
  an opt-in authenticated live mode and selectable ATM-volatility or delta-skew output.
- A callable ThetaData EOD time-series example builds `OptionsDataDFs`, reconstructs exact
  point-in-time chains, extracts rolling ATM volatility and delta skew, and produces Matplotlib
  plots for either metric.

### Changed

- The ThetaData ATM/skew and chain-report examples now default to the local SPY cache; authenticated
  live history remains an explicit opt-in path.
- CBOE SPX and VIX cache conversion now replaces legacy fitted terms with robust parity forwards
  and discounts plus `vanilla-option-pricers` implied volatilities, delta, and vega. SPX is treated
  as PM-settled SPXW at 16:00 New York; VIX uses its 09:30 morning SOQ convention.
- Normalized local caches now use schema version 3 and one physical `SliceColumn` schema across
  SPX, VIX, BTC, and ETH: UTC timestamps, Arrow strings, and `float64` numerics. CBOE schema-2
  caches must be rebuilt explicitly; metadata records the shared dtype policy and provider-specific
  observation, settlement, analytics, price, and source-fingerprint policies.
- Call-put parity fitting now uses inverse-spread weights, Huber reweighting, enforced discount
  bounds, and an optional externally supplied discount factor. The provider-neutral implementation
  now lives in `option_chain_analytics.fitters.forward_discount`.
- ThetaData keeps provider policy in its adapter: SOFR selection, point-in-time report alignment,
  rate staleness, US-equity/ETF scope, expiry timestamp, and provider-level discount bounds.
- ThetaData implied volatilities and Greeks continue to use `vanilla-option-pricers` exclusively;
  provider IVs are not mixed into OCA's normalized analytics.
- ThetaData option reports preserve call/put contracts and raw bid/ask quotes while deriving
  forwards and discounts from call-put parity and implied volatilities and Greeks through
  `vanilla-option-pricers`.
- The optional ThetaData extra installs `python-dotenv`, which ThetaData 1.0.10 imports but does
  not declare in its wheel metadata.

### Fixed

- Chain reports now use current Matplotlib primitives for ATM annotations and open-interest
  legends instead of removed `qis` helpers, and support filtered single-strike slices.

### Removed

- Removed the unused and untested CVXPY quote fitter, the `fitters` optional extra, and CVXPY from
  the `all` extra. Generic parity fitting remains part of the core installation.
- Removed the incomplete Yahoo snapshot adapter, its public lazy export, the `yahoo` extra, and the
  `yfinance` dependency from `all`. The deterministic simulated-data and injected ThetaData-client
  examples remain the credential-free workflows.

## [3.0.0] - 2026-08-16

### Changed

- Renamed the complete local SPX/VIX integration to CBOE terminology: the optional extra is now
  `cboe`, the provider enum is `DataSource.CBOE_LOCAL`, and the loader and mapper are
  `load_local_cboe_options_data` and `map_cboe_options_data`.
- Local files now resolve under `cboe_options/`, normalized caches identify themselves as
  `option_chain_analytics.cboe.normalized`, and source attributes use `cboe_options`.

### Removed

- Removed the pre-3.0 source-label API, extra, constants, cache identifier, and directory name.
  Existing normalized SPX/VIX caches must be rebuilt once to receive the CBOE cache metadata.

## [2.0.1] - 2026-08-16

### Added

- `build_local_cboe_options_cache`, which streams source Feather batches into one validated,
  compressed normalized Parquet cache per SPX/VIX underlying.
- Root `AGENTS.md` guidance covering point-in-time, provider, cache, licensing, dependency, and
  release invariants for automated coding agents.

### Changed

- Restored support for Python 3.10 and newer, with CI across Python 3.10-3.14 and Python 3.10
  fallbacks in project and distribution metadata checks.
- CBOE normalisation now always derives bid/ask implied volatilities from source row prices using
  the contemporaneous forward, discount factor, and time to maturity.
- `load_local_cboe_options_data` now prefers validated per-underlying Parquet caches while retaining
  source parsing as the fallback and supporting filtered point-in-time loads.
- Point-in-time reconstruction now supports an explicit `previous` observation policy that can
  only select data at or before the requested timestamp; exact selection remains the default.

### Fixed

- Scheduled chain construction now records the actual selected observation time and cannot borrow
  a later observation when the requested schedule timestamp is absent.
- Non-invertible CBOE quotes now produce `NaN` bid/ask IV rather than aborting normalization of a
  complete cache build.

## [2.0.0] - 2026-08-16

### Added

- `generate_simulated_options_data`, a deterministic offline `OptionsDataDFs` fixture for tests,
  examples, and documentation.
- A release-gating `examples/first_success.py` workflow and task-oriented Sphinx documentation.
- SPX/VIX CBOE fitted-chain mapping to the native option-panel schema.

### Changed

- Adopted a `src/` package layout and moved repository-only scripts to root `examples/`.
- Raised the minimum supported Python version to 3.14.
- Consolidated package metadata in `pyproject.toml` and moved provider integrations to optional
  extras so the offline data-container workflow does not install unrelated feeds.
- Made the MIT licence explicit and added `CITATION.cff`.
- Made provider modules lazy under `option_chain_analytics.data` so optional feeds are not imported
  merely to use simulated data.
- Preserved the historical `option_chain_analytics.data.chain_ts`, `.config`, and
  `.chain_loader_from_ts` import paths as compatibility modules for downstream research code.
- Local data and output paths now default to ignored repository directories and support
  `OCA_DATA_PATH` and `OCA_OUTPUT_PATH` overrides.
- Corrected `NearestStrikeOnGrid.BELOW` and `ABOVE` to select the lower and upper grid values,
  respectively; downstream SigmaStrats usage was updated to retain intended behavior.

### Fixed

- Removed obsolete AWS PostgreSQL trial-account configuration and machine-specific settings.

### Removed

- Legacy `setup.py` and `requirements.txt` metadata duplicated by `pyproject.toml`.
