---
myst:
  html_meta:
    description: >-
      Reconstruct BTC and ETH inverse option marks from earlier Deribit prints, inspect source times, archive public responses and verify an offline Parquet cache.
---

# Historical Deribit inverse options

*Author: [Artur Sepp](https://github.com/ArturSepp) / First recorded: [2026-12-21](https://github.com/ArturSepp/OptionChainAnalytics/commit/93b66e816eb4669250cc60ce49c1c2c9935d8957)*

Implemented in [option-chain-analytics](https://github.com/ArturSepp/OptionChainAnalytics).
Software citation: [CITATION.cff](https://github.com/ArturSepp/OptionChainAnalytics/blob/main/CITATION.cff).

Use this workflow when you have option trades and want to estimate both sides of a BTC or ETH call and put pair on an hourly clock. For recorded order books or quoted chains, use the [data source guide](data_sources.md). A reconstructed premium is an estimate. It carries no executable bid, ask or depth.

## Try the example offline

From a checkout with the package installed, run `python examples/deribit_history.py`. The example generates its own market, uses no credentials and writes no files. Run the following from the repository root to inspect the ETH case.

```python
import option_chain_analytics as oca
from examples.deribit_history import simulated_inputs

inputs = simulated_inputs("ETH")
history = oca.reconstruct_deribit_history(inputs)
panel = oca.OptionsDataDFs(**history.as_options_data())
sources = history.provenance
assert len(panel.chain_ts) == 8
assert (sources.source_time < sources.exchange_time).all()
print(sources[["exchange_time", "contract", "source_time", "trade_seq"]])
```

At 04:00 UTC the estimate uses the 03:55 put print. The 04:00 call first becomes eligible at 05:00. Each hour has two option rows. At 08:00 only the underlying market observation remains. Inspect `history.manifest` for policy and coverage and keep `history.provenance` when exporting the panel.

## Prepare observations

The caller supplies the requested pairs and their active periods. Strike selection, position sizing and profit and loss calculations belong downstream. Call `read_history_inputs` from `option_chain_analytics.deribit_history` with a ticker, three data frames and an explicit hourly clock. Times must be timezone aware and are normalized to UTC.

| Argument | Required fields and units |
|---|---|
| `candidates` | `entry`, `expiry`, `strike` in USD, `call` and `put` symbols, `forward_price` in USD and `forward_source` strictly before entry |
| `trades` | Same entry, expiry and strike, plus `contract`, `trade_time`, `trade_seq`, `price` and `mark_price` in coin, `index_price` in USD, `amount` in underlying units and `trade_iv_pct` in annual percent |
| `market` | Indexed by the complete clock. Include `index_price`, `last_price`, nullable `perp_mark_price` in USD and `interest_1h` as a signed decimal ending at that timestamp. Optional fields are `interest_8h`, `prev_index_price` and `delivery_price`. |
| `clock` | Consecutive hourly `DatetimeIndex` including the terminal market point |

```python
from option_chain_analytics.deribit_history import read_history_inputs

def prepare(ticker, pairs, prints, market):
    return read_history_inputs(ticker=ticker, candidates=pairs, trades=prints,
                               market=market, clock=market.index)
```

For the `inverse_prior_print_v1` policy the trade IV and premium imply a forward. The exchange mark and this forward imply the mark IV. The solver uses 31 bisections in each step. At each hour the latest eligible earlier print on either leg supplies the common IV. Sequence numbers resolve timestamp ties. There is no forward fill from a later print and no maximum age. Inspect `age_hr` before use. An absent prior source raises an error.

The active window includes entry and excludes expiry. Supply `active_until` as a timezone-aware index in candidate order for earlier ends. The forward is also the USD multiplier. Discounting is one, time is ACT/365, mark IV is annual decimal and delta is signed forward delta. Each Deribit option represents one BTC or one ETH. The 0.1 BTC order increment is independent of the one-coin contract size. See [Deribit conventions](data_sources.md#deribit-conventions). Quantities remain the caller's responsibility. Missing perpetual marks use the last price proxy, identified by `perp_observed=False`. Funding is retained separately from prices.

## Download only on explicit request

The core package supports in-memory valuation. Install `option-chain-analytics[deribit,cboe]` for HTTP and Parquet support. The existing `cboe` extra supplies PyArrow. Set `OCA_DATA_PATH` to a private raw directory and `OCA_CACHE_PATH` to a separate cache directory outside the repository. Use a licensed interval within the provider's current retention period. The following function performs a public GET only when called.

```python
import os
from pathlib import Path

import option_chain_analytics as oca
from option_chain_analytics.deribit_history import HistoryRequest, load_deribit_responses

def collect_prints(symbol, start, end):
    request = HistoryRequest("trades", symbol, start, end)
    raw = Path(os.environ["OCA_DATA_PATH"]) / "deribit"
    manifest = oca.download_deribit_history(request, raw)
    rows = load_deribit_responses(request, raw)
    return manifest, rows
```

For example, call `collect_prints(symbol, start, end)` with a listed option symbol and aware UTC times. To replay an existing archive, pass the identical request and raw directory to `load_deribit_responses` alone. The returned records use provider field names. For options, convert epoch milliseconds with `pd.to_datetime(..., unit="ms", utc=True)` and map `instrument_name`, `timestamp` and `iv` to `contract`, `trade_time` and `trade_iv_pct`. Attach your pair keys before validation. Request enough pre-entry observations to locate a valid prior print.

Intervals are half-open and limited to 31 days per request. The same request resumes verified pages or reuses its completed archive. Choose a new directory for a fresh observation. The manifest records the endpoint, parameters, UTC receipt times, page counts and content hashes. Missing, conflicting or incomplete published pages cause errors. Handle `HistoryError` for provider, coverage or archive failures.

| Request kind | Instrument and interpretation |
|---|---|
| `catalogue` | BTC or ETH and `required` as a tuple of expired option symbols. Only that subset is verified. |
| `trades` and `last_trade` | Instrument name. Use the latter for one final print strictly before a boundary. |
| `candles` and `future_candles` | Perpetual and dated future respectively. Supply bar-open times and use completed bars at `close_time`. |
| `option_candles` | Inverse option. Read hourly OHLC, volume and cost at `close_time`. Only completed bars may enter a decision. |
| `funding` | Perpetual. Align by the interval-ending time. |
| `delivery` | BTC or ETH. The observation time `available_at` is the receipt time. Historical publication time is unknown. Keep this diagnostic separate from tradable inputs. |

Check current [history availability](https://support.deribit.com/hc/en-us/articles/41177084651677-15-December-2026), [request limits](https://docs.deribit.com/articles/rate-limits) and [data terms](https://support.deribit.com/hc/en-us/articles/25944532191645-Deribit-Exchange-Membership-Terms-Deribit-FZE) before calling a provider or sharing any data. Keep original responses private.

### Longer hourly ranges and expired options

Use `HistoryRequest.hourly_windows` to split a range into consecutive windows of at most 28 days. Each window keeps its own resumable archive. Use timezone-aware hour boundaries and an exclusive end. To align a candle with funding at time `t`, take the bar that opens one hour earlier and finishes at `t`.

```python
def collect_hourly(kind, instrument, first, stop, raw):
    for request in HistoryRequest.hourly_windows(kind, instrument, first, stop):
        oca.download_deribit_history(request, raw)
        yield from load_deribit_responses(request, raw)
```

Check the instrument listing time before requesting option candles. If a series begins after the requested start, verify the first available trading hour separately and explicitly narrow the request. The downloader rejects missing hours within a request. A returned zero-volume candle carries no evidence of a trade during that hour.

Deribit [announced a two-year history limit](https://support.deribit.com/hc/en-us/articles/41177084651677-15-December-2026) for its public history node. Check coverage for each route. An empty trade result does not establish that an expired contract never traded. Option candles contain transaction prices and volumes. They cannot establish the exchange mark, trade IV, order within the hour, or executable spread. Keep estimates from candles separate from trade-based mark reconstruction.

## Save and verify a generation

Use actual source files under `OCA_DATA_PATH`. The example below assumes the three named files supplied the validated inputs. Record the generation ID for repeatable reads.

```python
def save_and_check(inputs):
    from option_chain_analytics import build_deribit_history_cache, load_local_deribit_history

    manifest = build_deribit_history_cache(
        inputs, sources={"pairs": "pairs.csv", "trades": "trades.parquet", "market": "market.parquet"}
    )
    return load_local_deribit_history(inputs.ticker, generation=manifest.parent.name)
```

Each generation stores the option panel, market and provenance together. A read checks fingerprints and never downloads or repairs data. The reader defaults to the latest published generation. Optional `start` and `end` are inclusive. `lookback` extends the start backwards. A `contracts` filter restricts the option legs and their provenance while preserving the underlying clock.
