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
roll expiry. With the package installed, run this from the repository root:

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

## Reproducible released workflow

The tested support floor for this first-use workflow is **option-chain-analytics 5.3.0** on
Python 3.12. This is a verified floor, not the historical introduction version. The commands
below pin release **6.0.2** and its matching immutable script. Install core without extras; save
and run the existing package-owned script in a working directory outside synchronized folders:

```powershell
python -m pip install "option-chain-analytics==6.0.2"
python -c "from importlib.metadata import version; import option_chain_analytics as p; print(version('option-chain-analytics')); print(p.__file__)"
Invoke-WebRequest -Uri 'https://raw.githubusercontent.com/ArturSepp/OptionChainAnalytics/e5f4309dda17a3fc33c728b7ec709bedb9fcb3d3/examples/first_success.py' -OutFile first_success.py
python first_success.py
```

Installation and saving the script need internet access; the calculation below runs offline.
Measure installation separately from execution, and allow any first Numba compilation to finish.
No universal time-to-first-result is promised.

The example uses exact observation-time selection. See the
[point-in-time rules](point_in_time.md) for selecting the previous observation and
the [data-sources guide](data_sources.md) for empirical inputs.

[Stable documentation](https://optionchainanalytics.readthedocs.io/en/stable/) is the release channel;
[latest](https://optionchainanalytics.readthedocs.io/en/latest/) follows main and may include unreleased changes. Check the build's
source version; a stable alias is not proof of the latest PyPI upload. Existing figures,
results and conventions below remain the canonical example's contract.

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
