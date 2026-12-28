---
myst:
  html_meta:
    description: >-
      Convert one point-in-time OCA SlicesChain to an OptionChain for calibration with the optional StochVolModels research adapter.
---

# Calibrate a reconstructed chain in StochVolModels

*Author: [Artur Sepp](https://github.com/ArturSepp) / First recorded: [2026-12-26](https://github.com/ArturSepp/OptionChainAnalytics/commit/aa8382fb1471ebd076b667f4fc69b68f17b2bf83)*

Implemented in [option-chain-analytics](https://github.com/ArturSepp/OptionChainAnalytics).
Software citation: [CITATION.cff](https://github.com/ArturSepp/OptionChainAnalytics/blob/main/CITATION.cff).

The StochVolModels adapter `option_chain_from_oca` consumes one `SlicesChain`.
It uses the actual observation time as the origin for maturity targets.
The labels below request expiries at offsets of 7 and 21 calendar days.

Install the adapter with `pip install "stochvolmodels[research]"`. This fragment
is not executed here. It assumes the panel and exact observation time from
[point-in-time reconstruction](point_in_time.md) and a chain with matching expiries.

```python
import option_chain_analytics as oca
from stochvolmodels.fitters.adapters import option_chain_from_oca

chain = oca.create_chain_at_time(options_data=options_data, value_time=value_time)
svm_chain = option_chain_from_oca(chain=chain, days_map={'1w': 7, '1m': 21})
```

Check units and identifiers in the StochVolModels
[adapter guide](https://github.com/ArturSepp/StochVolModels/blob/main/src/stochvolmodels/fitters/adapters/README.md)
and [data table](https://github.com/ArturSepp/StochVolModels/blob/main/src/stochvolmodels/data/README.md#user-content-module-reference).
See [option chain conventions](https://github.com/ArturSepp/StochVolModels/blob/main/docs/option_chains_and_conventions.md#user-content-units-and-quotation)
for forward, discount and volatility inputs.
