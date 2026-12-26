---
myst:
  html_meta:
    description: >-
      Run an offline Python example with 30 synthetic option contracts. Reconstruct a chain, read the front-expiry ATM strike and implied volatility, and select a weekly expiry.
---

# Python option chain example with ATM volatility and weekly expiry

*Author: [Artur Sepp](https://github.com/ArturSepp) / First recorded: [2026-08-16](https://github.com/ArturSepp/OptionChainAnalytics/commit/312512765e5dcdd44fdd90103a26eac6837640ff)*

Implemented in [option-chain-analytics](https://github.com/ArturSepp/OptionChainAnalytics).
Software citation: [CITATION.cff](https://github.com/ArturSepp/OptionChainAnalytics/blob/main/CITATION.cff).

<a id="first-success"></a>

Reconstruct a synthetic option chain at its first observation, read the front
expiry's at-the-money (ATM) strike and implied volatility, and select the weekly
roll expiry. The offline workflow has a verified support floor of
**option-chain-analytics 5.3.0** on Python 3.12. Install the core package with
`pip install option-chain-analytics`. The following example needs no checkout.
The comments round volatility and skew to four decimal places.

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

## Run the repository example

From a matching source checkout, run the script below. The current script imports
the roll helpers from the package root, available from 6.3.0.

```console
python examples/first_success.py
```

The script prints 30 contracts at the first observation. The nearest strike is
100.00, its annualised implied volatility is 20.57%, and the weekly roll selects
12 January 2024:

```text
contracts_at_first_time=30
expiries=['12Jan2024', '19Jan2024', '16Feb2024']
first_expiry_atm=100.00, vol=0.2057
weekly_roll_expiries=['12Jan2024']
```

The Black-Scholes-Merton fixture generates calls and puts at five strikes for
each of three expiries and includes two observation times with aligned spot prices.
The calculation runs offline without a provider account.

## Observation time and versions

The example uses exact observation-time selection. See the
[point-in-time rules](point_in_time.md) for selecting the previous observation and
the [data-sources guide](data_sources.md) for empirical inputs.

[Stable documentation](https://optionchainanalytics.readthedocs.io/en/stable/) follows the release channel.
[Latest documentation](https://optionchainanalytics.readthedocs.io/en/latest/) follows main and may include
unreleased changes. Check the version shown in the build.

## Python source

This is the script used for the checkout command above.

```{literalinclude} ../examples/first_success.py
:language: python
:linenos:
```

The output must end with a finite ATM strike/volatility and
`weekly_roll_expiries=['12Jan2024']`. Tests also verify deterministic equality, declining time to
maturity for the same contracts, quote ordering, and put-call parity.

The synthetic surface is a fixture, not calibrated market data. It is intended for tutorials,
visualisations, and integration tests; empirical conclusions require a documented empirical feed.
