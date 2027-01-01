# option-chain-analytics

*Author: [Artur Sepp](https://github.com/ArturSepp) / First recorded: [2023-02-03](https://github.com/ArturSepp/OptionChainAnalytics/commit/72d2e05805d09deca91bfbfe94425f2e46130c79)*

Implemented in [option-chain-analytics](https://github.com/ArturSepp/OptionChainAnalytics).
Software citation: [CITATION.cff](https://github.com/ArturSepp/OptionChainAnalytics/blob/main/CITATION.cff).

[Publications and BibTeX](https://artursepp.github.io/ArturSepp/publications/?utm_source=github&utm_medium=readme&utm_campaign=OptionChainAnalytics&utm_content=publications) · [Research, talks and slides](https://artursepp.com/research/?utm_source=github&utm_medium=readme&utm_campaign=OptionChainAnalytics&utm_content=research)

**Point-in-time option-chain containers, feed normalisation, reconstruction, and queries for quantitative research**

OCA is the data-container layer: provider credentials and data rights, stochastic-volatility
models, strategy backtests, and proprietary datasets remain separate.

**Install:** `pip install option-chain-analytics` · **Import:** `option_chain_analytics` · **Status:** Beta

[![PyPI](https://img.shields.io/pypi/v/option-chain-analytics?style=flat-square)](https://pypi.org/project/option-chain-analytics/)
[![Python](https://img.shields.io/pypi/pyversions/option-chain-analytics?style=flat-square)](https://pypi.org/project/option-chain-analytics/)
[![CI](https://github.com/ArturSepp/OptionChainAnalytics/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/ArturSepp/OptionChainAnalytics/actions/workflows/ci.yml)
[![Docs](https://readthedocs.org/projects/optionchainanalytics/badge/?version=latest)](https://optionchainanalytics.readthedocs.io/en/latest/)
[![License](https://img.shields.io/github/license/ArturSepp/OptionChainAnalytics.svg?style=flat-square)](LICENSE)
[![Downloads](https://static.pepy.tech/badge/option-chain-analytics)](https://pepy.tech/project/option-chain-analytics)
[![Monthly](https://static.pepy.tech/badge/option-chain-analytics/month)](https://pepy.tech/project/option-chain-analytics)

**Documentation:** [optionchainanalytics.readthedocs.io](https://optionchainanalytics.readthedocs.io/en/latest/) ·
[schema contract](docs/schema.md) · [point-in-time reconstruction](docs/point_in_time.md) ·
[data-source guide](docs/data_sources.md) · [examples guide](examples/README.md)

| Task | Where to start |
|---|---|
| Load a provider's quotes into one panel | [Data sources](docs/data_sources.md) |
| Rebuild the chain as it stood at a past time | [Point-in-time reconstruction](docs/point_in_time.md) |
| ATM volatility, skew, strikes by delta, roll expiries | [Chain and roll queries](docs/queries.md) |
| Check quote quality and parity | [Quote diagnostics](docs/quote_diagnostics.md) |
| Calibrate a model to the chain | [StochVolModels adapter](docs/stochvolmodels.md) |
| Look up a function | [Python API reference](docs/api.md) |

![Synthetic rolling ATM implied volatility falls in February before rising above 25%.](https://raw.githubusercontent.com/ArturSepp/OptionChainAnalytics/main/docs/_static/readme/rolling_atm_volatility.png)

*Rolling at-the-money (ATM) volatility for the first expiry with at least seven days remaining.
[`tools/generate_readme_figures.py`](tools/generate_readme_figures.py) generates the chart from 42 synthetic observations.*

---

## Why option-chain-analytics

Provider feeds disagree on schemas, timestamps, identifiers, units, and available fields, and a
scheduled research path that reads them directly can silently select future data. OCA normalises
those feeds into one long-form `OptionsDataDFs` panel, then reconstructs an auditable
`SlicesChain` at an exact observation time or the latest explicitly requested prior observation.

### Key differentiators

- **One schema for every feed.** `SliceColumn` defines the common option-feed schema — source
  time, contract, forward, discount factor, strike, expiry, quote, implied volatility, Greeks,
  volume, and open interest — and every adapter (simulated, CBOE, Deribit/Tardis, ThetaData,
  and the FX broker smile adapter) lands on it; see the [schema contract](docs/schema.md).
- **Point-in-time by contract.** Observation and expiry timestamps are timezone-aware; exact
  lookup is the reconstruction default, and scheduled studies can explicitly select the latest
  previous observation but never a later one; see [point-in-time reconstruction](docs/point_in_time.md).
- **Stated units.** Volatilities are decimals (`0.20` means 20%), time to maturity is in years,
  and each adapter must preserve and document its price/multiplier convention.
- **Analytics delegated, not duplicated.** Every bid, mark, and ask implied volatility and every
  mark Greek is computed by `vanilla-option-pricers`; the call-put parity utility under
  `option_chain_analytics.utils` has no provider or optional-solver dependency.
- **A credential-free path.** The deterministic simulated-data path exercises the same containers
  and queries as the optional empirical adapters.

### When to use it — and when not

Use `option-chain-analytics` to normalise option feeds into one panel, to reconstruct a chain at
an exact historical observation time, to query one expiry for ATM, delta-strike, volatility,
open-interest and execution-price values, to run quote-quality and parity diagnostics, and to
build resumable local caches for repeated empirical studies.

OCA is the data-container layer: provider credentials and data rights, stochastic-volatility
models (see [`stochvolmodels`](https://github.com/ArturSepp/StochVolModels)), strategy
backtests, and proprietary datasets remain separate. Vanilla pricing is
[`vanilla-option-pricers`](https://github.com/ArturSepp/VanillaOptionPricers); portfolio
analytics and reporting are [`qis`](https://github.com/ArturSepp/QuantInvestStrats).

## Installation

The current source requires Python 3.11.5 or newer. CI covers Python 3.11 through 3.14.
Python 3.10 users must remain on the 5.3.x release line.

Install the published package:

```bash
pip install option-chain-analytics
```

Provider-specific integrations are optional:

| Extra | Capability |
|---|---|
| `cboe` | Local Arrow/Feather CBOE fitted-chain files |
| `deribit` | [Historical inverse options](docs/deribit_history.md) and live Deribit HTTP helpers. Add `cboe` for Parquet cache operations. |
| `bloomberg` | Bloomberg retrieval through `bbg-fetch` |
| `thetadata` | ThetaData national EOD equity/ETF option reports (Python 3.12+) |
| `docs`, `all` | Documentation, or every optional integration |

For example, `pip install "option-chain-analytics[cboe]"` installs the CBOE file dependency without
installing unrelated network providers. Contributor test and lint tools live in the locked `test`
and `lint` dependency groups rather than a published `dev` extra; see [Testing](#testing).

Empirical datasets are not distributed. `OCA_DATA_PATH` holds raw provider archives,
`OCA_CACHE_PATH` holds normalised reusable chains, and `OCA_OUTPUT_PATH` holds generated
reports; their source-checkout defaults are the ignored `data/`, `resources/`, and `outputs/`
directories. The [data catalogue](docs/data_sources.md#canonical-data-catalogue-and-storage)
defines every supported provider directory, cache filename, and loader.

## Table of contents

1. [Why option-chain-analytics](#why-option-chain-analytics)
2. [Installation](#installation)
3. [Statement of need](#statement-of-need)
4. [Overview](#overview)
5. [Five-minute quickstart](#five-minute-quickstart)
6. [Examples](#examples)
7. [Testing](#testing)
8. [Changelog](#changelog)
9. [Feedback & contributing](#feedback-contributing)
10. [Citation](#citation)
11. [Ecosystem](#ecosystem)
12. [License](#license)
13. [Disclaimer](#disclaimer)

## Statement of need

Empirical option research needs a public, auditable input layer: a chain reconstructed at a
stated observation time from a stated provider record, with stated units and no look-ahead, so
that a replication can start from the same object the study used. OCA provides that layer.
[VolTradingStrats](https://github.com/ArturSepp/VolTradingStrats) implements option strategy
backtests and the [Quantitative Finance inverse-options replication](https://github.com/ArturSepp/VolTradingStrats/blob/main/papers/crypto_options_qf_2024/README.md).
The offline examples use model calculations and simulated data. Replaying historical
results requires the corresponding licensed inputs. Dataset licences and access terms
are separate from the software licence. The paper replications in StochVolModels use
OCA through its optional research workflow.

### Research that loads its option data through OCA

| Paper | What uses OCA | Where |
|---|---|---|
| Sepp, A. and Rakhmonov, P. (2023), *Log-normal Stochastic Volatility Model with Quadratic Drift*, [IJTAF 26(8)](https://www.worldscientific.com/doi/10.1142/S0219024924500031) | `load_tardis_hourly_options_data` loads hourly BTC and ETH option histories | [LogSV replication](https://github.com/ArturSepp/StochVolModels/tree/main/papers/logsv_model_with_quadratic_drift_ijtaf_2023) |
| Sepp, A. and Rakhmonov, P. (2026), [*What Is a Robust Stochastic Volatility Model? Measure Changes, Martingality and a Common Pricing Method*](https://arxiv.org/abs/2612.36323). Revised 22 December 2026. Submitted to *Frontiers of Mathematical Finance*. Earlier version [SSRN 4647027](https://ssrn.com/abstract=4647027) | `load_thetadata_eod_cache` loads SPXW, GLD and TLT end-of-day surfaces | [Volatility model comparison](https://github.com/ArturSepp/StochVolModels/tree/main/papers/robust_volatility_models_2026) |
| Liu, F., Packham, N. and Sepp, A. (2027), *Jump risk premia in the presence of clustered jumps*, forthcoming in *SIAM Journal on Financial Mathematics* ([2025 preprint](https://arxiv.org/abs/2510.21297)) | `load_tardis_eod_options_data` loads BTC and ETH option chains at 08:00 UTC | [Clustered jumps replication](https://github.com/ArturSepp/StochVolModels/tree/main/papers/jump_risk_premia_clustered_jumps_sifin_2027) |

## Overview

From 6.3.0, names in [`option_chain_analytics.api.CORE_API`](src/option_chain_analytics/api.py)
keep their signatures within a major version. Provider adapter modules may change in a
minor release with a changelog entry.

The installable package lives under `src/option_chain_analytics/`; repository-only scripts live in
`examples/`. Provider adapters own feed-specific choices such as report alignment, rate symbols,
settlement timestamps, product scope, and admissible bounds; reusable numerical kernels live
separately under `option_chain_analytics.utils`. Component development diagnostics live beside
their implementation in `src/option_chain_analytics/**/run_local/*_run.py`, expose `Locals` and
`run_local(local=...)`, and are excluded from distributions (the `run_local` folders use implicit
namespace-package support and contain no `__init__.py`). Raw datasets, normalised caches, agent
reports, and generated outputs live in ignored `data/`, `resources/`, `agents/`, and `outputs/`
directories.

Data model:

- `OptionsDataDFs` holds an option-observation panel (`chain_ts`) plus an aligned spot-price frame.
- `SlicesChain` reconstructs all available expiries at one exact observation time.
- `ExpirySlice` provides call/put, ATM, delta-strike, volatility, open-interest, and execution-price
  queries for one expiry.
- `SliceColumn` defines the common option-feed schema, including source time, contract, forward,
  discount factor, strike, expiry, quote, implied volatility, Greeks, volume, and open interest.

### Analytics at a glance

| Area | What the package computes |
|---|---|
| Normalisation | Provider feeds (deterministic simulator, local CBOE fitted-chain files, Deribit/Tardis crypto histories, ThetaData national EOD reports) → one long-form `OptionsDataDFs` panel on the `SliceColumn` schema; the CBOE mapper infers bid/ask implied volatilities from source bid/ask prices with the contemporaneous forward, discount factor and time to maturity |
| FX broker smiles | Reconstruct five mid-IV pillars from at-the-money volatility, risk reversals and market strangles with `FXSmileQuote` and `fx_smile_to_options_data` in OCA 6.1 and later. See [FX broker smiles](docs/data_sources.md#fx-broker-smiles). |
| Reconstruction | `create_chain_at_time` → `SlicesChain` at an exact observation time, or the latest explicitly requested prior observation, never a later one; every provider report retains its actual timestamp |
| Queries | Select strikes by delta, inspect open interest and execution prices, and choose roll expiries. From 6.3.0, use `compute_atm_vol_skew_timeseries` for [rolled ATM volatility and skew](docs/queries.md). |
| Diagnostics | Quote-quality, parity and source-row diagnostics on synthetic or empirical data, exact-pair parity attribution and recovery from original records; see [quote diagnostics](docs/quote_diagnostics.md) |
| Caches | Normalised Parquet caches per underlying (`build_local_cboe_options_cache`, `build_thetadata_eod_cache` / `load_thetadata_eod_cache` with resumable monthly partitions, schema and source-file fingerprints, stale-cache rejection); standardized local SPX, VIX, BTC and ETH cache construction |
| Reports | Cache-first ATM/skew time-series plots and multi-expiry PDF chain reports (`run_chain_report`) |

## Five-minute quickstart

After `pip install option-chain-analytics`, run this offline example. The synthetic chain
has three expiries. The comments show the numerical results rounded to four decimal places.

```python
import option_chain_analytics as oca

options_data = oca.generate_simulated_options_data()
value_time = options_data.get_timeindex()[0]
chain = oca.create_chain_at_time(options_data=options_data, value_time=value_time)
front_id = next(iter(chain.expiry_slices))
print(list(chain.expiry_slices))                        # ['12Jan2024', '19Jan2024', '16Feb2024']
print(chain.get_atm_vol(slice_id=front_id))             # 0.2057
print(chain.get_skew(slice_id=front_id, delta=0.25))    # -0.12
```

The [repository example](examples/first_success.py) also selects the weekly roll expiry.
From 6.3.0 it imports the roll helpers from the package root.

```bash
git clone https://github.com/ArturSepp/OptionChainAnalytics.git
cd OptionChainAnalytics
python examples/first_success.py
```

The script prints the following results.

```text
ticker=SYNTH
observation_times=2
contracts_at_first_time=30
expiries=['12Jan2024', '19Jan2024', '16Feb2024']
first_expiry_atm=100.00, vol=0.2057
weekly_roll_expiries=['12Jan2024']
```

See the [offline guide](docs/first_success.md) for the calculation and supported versions.

## Examples

### Highlighted examples

**Local CBOE fitted-chain files** require the `cboe` extra and local data.
From 6.3.0, load one day directly into an `OptionsDataDFs` panel.

```python
import option_chain_analytics as oca

options_data = oca.load_options_data(
    data_source=oca.DataSource.CBOE_LOCAL,
    ticker='SPX',
    start='2023-01-03',
    end='2023-01-03',
)
```

For repeated empirical studies, build one normalised Parquet cache per underlying with
`build_local_cboe_options_cache(ticker='SPX')`; the normal loader uses a valid cache
automatically and still accepts `start`/`end` filters, and OCA rejects stale caches. CBOE data
supplies implied forwards but no independent spot series: pass `spot_data`, or use
`is_use_front_forward_as_spot=True` only for visualisation; a forward proxy is not a valid spot
return series for backtesting.

**ThetaData EOD cache, reconstruction and report** (the `thetadata` extra; the official client
reads `THETADATA_API_KEY`, and credentials and raw provider responses are never written to OCA's
normalised cache):

```python
import pandas as pd

from option_chain_analytics import (
    build_thetadata_eod_cache, create_chain_at_time, load_thetadata_eod_cache,
)

cache_root = build_thetadata_eod_cache(
    ticker='NVDA',
    start_date='2023-06-01',
    min_dte=0,
    max_dte=60,
    strike_range=20,
)
nvda_july = load_thetadata_eod_cache(cache_root, start_date='2026-07-01', end_date='2026-07-31')

# Every provider report retains its actual timestamp; reconstruct the chain exactly at one of them
value_time = nvda_july.get_timeindex()[-1]
chain = create_chain_at_time(nvda_july, value_time)
print('value_time:', chain.value_time)
print('expiries:', list(chain.expiry_slices))
print('contracts:', len(chain.options_df))
```

The builder requests one month at a time and checkpoints each completed partition, so an
interrupted request can be rerun safely; monthly Parquet files are only the resumable physical
layout and the loader returns one continuous `OptionsDataDFs`. Index options with
product-specific or AM settlement conventions are deliberately outside this adapter. The adapter
records the provider's actual EOD report time, joins only an underlying report available at or
before that time, and preserves both calls and puts; direct snapshot and time-series loads
retrieve ThetaData SOFR EOD by default to anchor the discount factor and then infer forwards from
parity (`rate_symbol=None` for a parity-only fit), while the partitioned cache builder uses the
parity-only policy. The equivalent repository commands:

```bash
python examples/build_thetadata_eod_cache.py --ticker NVDA --start-date 2023-06-01
python examples/run_chain_report.py --ticker NVDA --date 2026-07-17 --output nvda_chain_report.pdf
```

### Runnable examples

OCA 6.1 adds [synchronized ThetaData ETF snapshots](examples/README.md#synchronized-etf-snapshots-with-thetadata)
and [HYG and GLD acquisition scripts](examples/README.md#hyg-and-gld-quote-studies) for private
research data. The FX smile guide includes a synthetic example that runs without Bloomberg.

The [examples guide](examples/README.md) lists every script, its required data, whether it makes a
network request, and its output. Removed research prototypes are not retained as runnable
examples.

- [`first_success.py`](examples/first_success.py) — generated deterministic panel; reconstructed
  chain, ATM volatility, and roll selection. No network.
- [`quote_diagnostics.py`](examples/quote_diagnostics.py) — generated panel with explicit
  injected defects; quote quality, parity, source-row exclusions and optional diagnostic figures.
- [`retrospective_freshness.py`](examples/retrospective_freshness.py) and
  [`parity_attribution.py`](examples/parity_attribution.py) — repository-only
  calibration-frozen event-age/asynchrony policy, and exact-pair parity attribution and recovery
  from original records, on generated data.
- [`fetch_thetadata_eod.py`](examples/fetch_thetadata_eod.py) — a single-expiry example;
  synthetic, deterministic and credential-free without `--live`, ATM volatility and/or 25-delta
  skew for one expiry with it.
- [`build_thetadata_eod_cache.py`](examples/build_thetadata_eod_cache.py),
  [`fetch_thetadata_atm_timeseries.py`](examples/fetch_thetadata_atm_timeseries.py),
  [`run_chain_report.py`](examples/run_chain_report.py) — resumable monthly EOD partitions,
  cache-first rolling ATM-volatility or skew plots, and the multi-expiry PDF chain report.

## Testing

```bash
uv sync --locked --group test
uv run --no-sync pytest -q
uv run --locked --only-group lint ruff check .
```

Automated checks use `tests/test_*.py` and need no provider credentials; the credential-free
simulated-data path exercises the same containers and queries as the optional empirical
adapters. The documentation and distribution checks from a source checkout are:

```bash
uv sync --python 3.13 --locked --extra docs
uv run --no-sync python -m sphinx -E -W --keep-going -b html docs docs/_build/html
uv build --sdist --clear --out-dir dist
uv build --wheel dist/*.tar.gz --out-dir dist
uv run --no-project python tools/verify_distribution.py dist
```

## Changelog

Release history is maintained in [CHANGELOG.md](CHANGELOG.md).

## Feedback & contributing <a name="feedback-contributing"></a>

- **Bug:** [report a reproducible bug](https://github.com/ArturSepp/OptionChainAnalytics/issues/new?template=bug_report.yml), including the package version, Python/platform, provider or simulated-data path, timestamps, and expected versus actual result.
- **Feature:** [request a feature](https://github.com/ArturSepp/OptionChainAnalytics/issues/new?template=feature_request.yml), explaining which field, provider, or normalisation workflow is missing, the current workaround, and the smallest useful API.
- **Question or methodology:** search or open an [issue](https://github.com/ArturSepp/OptionChainAnalytics/issues) and name the adapter, schema column, or point-in-time rule involved.
- **Contribution:** read [CONTRIBUTING.md](CONTRIBUTING.md) for the data-licensing boundary, development commands, point-in-time rules, and pull-request guidance.

## Citation

Machine-readable citation metadata is provided in [`CITATION.cff`](CITATION.cff).

A copyable software citation is:

```bibtex
@software{sepp2026optionchainanalytics,
  title={option-chain-analytics: Point-in-time option-chain containers, feed normalisation, reconstruction, and queries for quantitative research},
  author={Sepp, Artur},
  year={2026},
  version={6.4.0},
  url={https://github.com/ArturSepp/OptionChainAnalytics}
}
```

## Ecosystem

This package is part of an open-source Python stack for quantitative finance. The
[ArturSepp profile](https://github.com/ArturSepp) is the canonical catalogue:

| Package | Purpose |
|---|---|
| [`qis`](https://github.com/ArturSepp/QuantInvestStrats) | Performance analytics, backtesting, and factsheet reporting |
| [`optimalportfolios`](https://github.com/ArturSepp/OptimalPortfolios) | Portfolio construction and rolling backtesting |
| [`factorlasso`](https://github.com/ArturSepp/factorlasso) | Sparse factor-model estimation |
| [`bbg-fetch`](https://github.com/ArturSepp/BloombergFetch) | Bloomberg data in pandas DataFrames |
| [`option-chain-analytics`](https://github.com/ArturSepp/OptionChainAnalytics) *(this package)* | Point-in-time option-chain data and queries |
| [`vanilla-option-pricers`](https://github.com/ArturSepp/VanillaOptionPricers) | Numba-vectorised BSM and Bachelier pricing |
| [`stochvolmodels`](https://github.com/ArturSepp/StochVolModels) | Stochastic-volatility pricing and calibration |
| [`vol-trading-strats`](https://github.com/ArturSepp/VolTradingStrats) | Option strategy backtests with delta hedging and P&L attribution |
| [`trendfollowing`](https://github.com/ArturSepp/TrendFollowingSystems) | Closed-form trend-following analytics |
| [`privateassets`](https://github.com/ArturSepp/privateassets) | Multi-factor PME for private assets |
| [`goal-based-allocation`](https://github.com/ArturSepp/GoalBasedAllocation) | Goal-based allocation under regime-switching jump-diffusions |

OCA depends on `qis` for general time-series and visualisation utilities and on
`vanilla-option-pricers` for vanilla prices, Greeks, and implied-volatility inversion. `bbg-fetch`
is an optional provider integration. OCA remains upstream of `stochvolmodels`, which consumes it
only through the optional research workflow.

## License

The software is released under the [MIT License](LICENSE). The software licence does not grant
rights to any empirical dataset loaded through an optional provider integration.

## Disclaimer

`option-chain-analytics` is distributed FREE & WITHOUT ANY WARRANTY under the MIT License. See
[LICENSE](LICENSE) in the release for details. Use the routes in
[Feedback & contributing](#feedback-contributing) for bugs, feature requests and
methodology questions.
