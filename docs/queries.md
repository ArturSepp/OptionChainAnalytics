---
myst:
  html_meta:
    description: >-
      Queries on a reconstructed option chain with option-chain-analytics: the maturity map, ATM
      strike and implied volatility on the strike grid, the BELOW and ABOVE grid convention, and
      weekly roll expiries.
---

# Chain and roll queries

*Author: [Artur Sepp](https://github.com/ArturSepp) / First recorded: [2026-08-16](https://github.com/ArturSepp/OptionChainAnalytics/commit/312512765e5dcdd44fdd90103a26eac6837640ff)*

Implemented in [option-chain-analytics](https://github.com/ArturSepp/OptionChainAnalytics).
Software citation: [CITATION.cff](https://github.com/ArturSepp/OptionChainAnalytics/blob/main/CITATION.cff).

## Read one expiry

An observation contains one `SlicesChain`. Each `ExpirySlice` holds calls and puts
for one expiry. The synthetic example uses UTC times and annualised decimal
implied volatility (IV). Run the blocks in order.

```python
import option_chain_analytics as oca

options_data = oca.generate_simulated_options_data()
value_time = options_data.get_timeindex()[0]
chain = oca.create_chain_at_time(options_data=options_data, value_time=value_time)
front = chain.get_expiry_slice(next(iter(chain.expiry_slices)))
atm_strike = front.get_atm_option_strike(oca.NearestStrikeOnGrid.NEAREST)
atm_vol = front.get_atm_vol(oca.NearestStrikeOnGrid.NEAREST)
assert atm_strike == 100.0
assert atm_vol > 0.0
```

## Query definitions

Let $F$ be the expiry forward, $K$ the strike and $w_i$ the open interest on row $i$.
The signed delta of a put is negative. At the money (ATM) refers to the forward.

| Query or rule | Definition |
|---|---|
| Slice forward | $F = \sum_i w_i F_i / \sum_i w_i$. If all weights are missing or zero, take the mean of available forwards. |
| Clean slice | Require positive bid, ask, mark and forward and non-missing bid, ask and mark IVs. |
| Joint slice | By default take puts with $K \le F$ and calls with $K \ge F$. Both sides can occur at equality. Explicit upper put and lower call limits replace the corresponding forward cuts. |
| `NEAREST` | Minimise absolute distance on the strike or delta grid. A tie takes the upper value. |
| `MAX_OI` | Compare the point immediately below the target with the first point at or above it. Take the lower point only if it has strictly more open interest. Equal weights select the upper point. Without weights use `NEAREST`. |
| `BELOW` and `ABOVE` | Choose the strictly lower or higher neighbour where available. All rules stop at the endpoints. |
| ATM volatility | Average the selected call and put mark IVs, taking the available side if only one exists. `ExpirySlice.get_atm_vol` defaults to `MAX_OI`. `SlicesChain.get_atm_vol` defaults to `NEAREST`. |
| Skew | The difference between call and put mark IVs divided by log strike distance. The default absolute delta is 0.25. |
| Execution price from 6.3.0 | `MARK` uses the mark. `MID` uses $(bid+ask)/2$ for two finite quotes and the mark otherwise. `BID_ASK` takes the ask for a positive quantity and the bid otherwise. A missing side stays missing. |

For absolute delta $d$, skew in decimal volatility per unit log-strike is

$$
\frac{\mathrm{IV}_{C}(d)-\mathrm{IV}_{P}(-d)}{\ln(K_C/K_P)}.
$$

The package function `get_contract_execution_price` defaults to the mark.
The chain method defaults to the trading side. The function applies a fractional
charge $c$ after selection, multiplying by $1+c$ for buys or $1-c$ otherwise.
Slippage is $\lvert P-\mathrm{mark}\rvert$ for the resulting price $P$.
Multiplication by `usd_multiplier` converts both amounts to USD per unit.
The [schema](schema.md) treats contract size separately.

## Choose a calendar expiry

From 6.3.0, import the calendar roll helpers from the package root.

```python
roll_ids = oca.get_roll_maturity_slices_at_value_time(
    options_data,
    value_time,
    maturity_selection=oca.RollMaturitySelection.WEEKLY_FRIDAY,
    is_apply_open_interest_filter=False,
    hour_offset=8,
)
assert roll_ids == ['12Jan2024']
```

The optional filter drops empty clean joint slices and those with fewer than
1,000 contracts of total open interest. Report whether you apply this threshold.

## Follow ATM volatility and skew through time

From 6.3.0, `compute_atm_vol_skew_timeseries` takes the dictionary returned by
`create_chain_timeseries`. At each schedule time $t$ it selects the earliest expiry
$T$ at least seven calendar days away by default. Days to expiry (DTE) measure
$T-t$ in fractional days. A row is omitted if no expiry qualifies or ATM volatility
is unavailable. An unavailable skew gives NaN.

```python
chains = oca.create_chain_timeseries(
    options_data=options_data,
    dates_schedule=options_data.get_timeindex(),
    time_selection='exact',
)
series = oca.compute_atm_vol_skew_timeseries(chains=chains)
assert series['expiry_id'].tolist() == ['12Jan2024', '19Jan2024']
assert series['dte'].iloc[1] == 7.0
assert (series['observation_time'] == series.index).all()
assert series['atm_vol'].round(8).tolist() == [0.20569386, 0.20675645]
assert series['skew'].round(8).tolist() == [-0.12, -0.12]
```

| Schedule and observation (UTC) | Expiry ID | DTE | ATM IV | Skew |
|---|---|---:|---:|---:|
| 5 Jan 2024 08:00 | 12Jan2024 | 7.33333333 | 0.20569386 | −0.12 |
| 12 Jan 2024 08:00 | 19Jan2024 | 7.00000000 | 0.20675645 | −0.12 |

The second expiry qualifies at exactly seven days. With
[previous selection](point_in_time.md), `observation_time` may precede the
`value_time` index. The roll still uses the scheduled time.

The following figures use the 42 business days from
`generate_simulated_options_history` (from 6.3.0). Both come from
[`tools/generate_readme_figures.py`](https://github.com/ArturSepp/OptionChainAnalytics/blob/main/tools/generate_readme_figures.py).
Run `python tools/generate_readme_figures.py` from the repository root to reproduce both.

![Synthetic ATM volatility falls to about 20.4% in February before rising above 25%.](_static/readme/rolling_atm_volatility.png)

The seven-day rule follows successive expiries. ATM IV reaches its low in February.

![Synthetic 25-delta skew remains negative over all 42 dates.](_static/readme/rolling_25d_skew.png)

The skew is negative throughout. The selected puts have higher IVs than the calls.
The chart multiplies the decimal slope by 100. See the [API reference](api.md)
for parameters and the [StochVolModels adapter](stochvolmodels.md) for calibration.
