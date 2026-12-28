# Option chain analytics package

*Author: [Artur Sepp](https://github.com/ArturSepp) / First recorded: [2026-12-26](https://github.com/ArturSepp/OptionChainAnalytics/commit/14251d20960f4c230ea8a8cbec3f6846d9cd06a7)*

Implemented in [option-chain-analytics](https://github.com/ArturSepp/OptionChainAnalytics).
Software citation: [CITATION.cff](https://github.com/ArturSepp/OptionChainAnalytics/blob/main/CITATION.cff).

Use the package root for public imports. An `OptionsDataDFs` panel groups observed
quotes by exchange time. A `SlicesChain` holds the expiries available at one such time.

```python
import option_chain_analytics as oca

panel = oca.generate_simulated_options_data()
time = panel.get_timeindex()[0]
chain = oca.create_chain_at_time(options_data=panel, value_time=time)
assert chain.value_time == time
```

## Source map

| File | Responsibility |
|---|---|
| [`__init__.py`](__init__.py) | Public names and lazy imports for historical Deribit operations. |
| [`api.py`](api.py) | Core names by task from 6.3.0. See the [API reference](../../docs/api.md). |
| [`conventions.py`](conventions.py) | Strike and execution price rules, expiry parsing and year fractions. |
| [`option_data.py`](option_data.py) | Option and futures histories, spot alignment and [panel schema](../../docs/schema.md). |
| [`option_chain.py`](option_chain.py) | Expiry slices, chain containers and [queries](../../docs/queries.md). |
| [`reconstruction.py`](reconstruction.py) | [Exact and previous observations](../../docs/point_in_time.md), schedules and rolled ATM volatility and skew. |
| [`local_path.py`](local_path.py) | Raw, cache and output roots in the [data catalogue](../../docs/data_sources.md). |
| [`deribit_history.py`](deribit_history.py) | Public types and operations for [inverse option histories](../../docs/deribit_history.md). |

## Following a quote

Start with the [adapter table](data/README.md) to identify the price units and clock.
Use [quote diagnostics](../../docs/quote_diagnostics.md) to check a snapshot before
passing it to [StochVolModels](../../docs/stochvolmodels.md). The [offline example](../../docs/first_success.md)
uses only simulated observations.
