## Python environment (mandatory)

- On this Windows workspace, always use **uv-managed Python 3.12** to create or repair
  environments, including build and test environments. Never use a Codex runtime, system
  Python, the `py` launcher or a bare `python` command as the base interpreter.
- In PowerShell set
  `$base = Join-Path $env:APPDATA 'uv\python\cpython-3.12-windows-x86_64-none\python.exe'`.
  If missing, run `uv python install 3.12` and recheck. If uv is off PATH, use
  `C:\Python\ArturSepp312\Scripts\uv.exe`. Stop if the managed runtime is unavailable.
- Keep environments under `C:\Python`. Never create, use or install into an environment in
  OneDrive. Report any existing OneDrive environment for removal.
- If the environment is missing, run `& $base -m venv C:\Python\OptionChainAnalytics312` before
  invoking any setup helper that requires the environment to exist.
- For repairs, back up `pyvenv.cfg` and the launchers. Preserve installed packages. For a
  standard Python 3.12 venv run `& $base -m venv --upgrade --without-pip C:\Python\OptionChainAnalytics312`.
  For a uv-created 3.12 environment (`uv =` in `pyvenv.cfg`), update only `home` to the
  directory returned by `Split-Path -Parent $base`. Preserve uv's launchers and settings.
- After creation or repair, run the environment's `Scripts\python.exe` with
  `-I -B -c "import encodings, sys; print(sys.version, sys.prefix, sys.base_prefix)"`.
  Verify Python 3.12, the intended environment and the managed base directory before proceeding.
- Use `C:\Python\OptionChainAnalytics312\Scripts\python.exe` for Python, tests, lint and package installation.
  Before any uv project command, set `$env:UV_PROJECT_ENVIRONMENT = 'C:\Python\OptionChainAnalytics312'`
  in the same shell. Never let uv create a checkout-local `.venv`. For `uv pip`, pass
  `--python C:\Python\OptionChainAnalytics312\Scripts\python.exe`.
- Run standard portfolio tasks through
  `& "$env:USERPROFILE\OneDrive\analytics\my_github\ArturSepp\scripts\repo_governance\Invoke-Repo.ps1" -Task verify`.
  Use `-Task check` or `-Task test` for a narrower run. The launcher selects this repository's
  external interpreter and routes generated state to C:.

<!-- BEGIN PRIVATE CI -->
## Local verification and private CI

- Run focused checks locally while editing. Before an authorised push, run the repository's
  local verification (use `Invoke-Repo.ps1 -Task verify` where registered). Batch related,
  verified commits into one push per milestone. Keep unrelated changes separate.
- The $12 monthly GitHub Free compute allowance is shared across each billing owner's
  private repositories. Keep paid usage at $0 with the spending limit enabled.
  Keep standard public CI intact. It does not consume this allowance.
- Before triggering private CI, check the owner's remaining allowance against the estimated
  cost of all jobs, using recent runtimes and accounting for runs in flight.
  Reserve room for required checks. Defer optional runs if usage is unknown. When the
  remaining allowance cannot cover a run, continue locally and report CI as pending
  until the allowance resets.
- Check the exact commit for queued, running or successful checks before dispatching.
  Avoid duplicate runs and empty trigger commits. Diagnose failures locally and retry
  only affected jobs when possible. Retry a billing failure only after the block clears.
- Preserve required PR, packaging and release checks. Report local results separately
  from hosted CI. Never bypass checks, enable paid usage or change repository visibility
  to work around a limit.
<!-- END PRIVATE CI -->

<!-- BEGIN ENVIRONMENT REUSE -->
## Environment reuse and cleanup on Windows

- Reuse `C:\Python\OptionChainAnalytics312` across branches, worktrees, tests, examples,
  documentation and retries. Check `sys.prefix` and the imported source path. Never
  repoint a shared editable install to another checkout. Use a fresh process or output
  directory for repeat runs. Do not create persistent environments per stage or task.
- Preserve explicitly required paper, production, candidate and rollback environments.
  Historical run instructions do not authorise recreating them. Never replace a missing
  production environment with a different version. Follow its qualification procedure.
- For a required clean install, use approved inputs locally or in an existing CI job.
  Locally use at most one temporary `C:\Python\OptionChainAnalyticsCheck312`. Run independent profiles
  sequentially from empty installs. Keep all existing test and isolation requirements.
  Never nest environments or accumulate package copies inside an existing environment.
- If the temporary path is occupied, report it and stop that check. Never choose another
  name or clear a pre-existing path. Set `UV_PROJECT_ENVIRONMENT` to the exact target
  and use its explicit interpreter. Save versions, artifact hashes and results before cleanup.
- In `finally` restore prior settings and remove only the temporary installation created by
  this run, including on failure. First verify ownership, the resolved absolute path, absence
  of links or junctions that could redirect deletion, and that no process is using it.
  Preserve shared caches. Removing any pre-existing environment needs explicit approval.
- Compare `C:\Python` before and after installation or release work. Report any residue.
  A completed check leaves no new temporary environment, package tree or build directory.
<!-- END ENVIRONMENT REUSE -->

<!-- BEGIN LOCAL RUNNERS -->
## Local Python runners (mandatory)

- Every local runner, including research scripts, backtests, diagnostics, examples and
  paper replication scripts, must define `class Locals(Enum)` and `run_local(local: Locals)`.
  This applies in every directory, even for a single case. Keep any additional parameters.
- The `if __name__ == '__main__':` guard must contain only a direct call to
  `run_local(local=Locals.<CASE>)` with an explicit enum member. Preserve the user's selected
  case and settings when editing. Put any run-all logic inside the dispatcher.
- Never replace `Locals` or `run_local` with `main()`, wrap the local entry point in `main()`,
  or route it through a command-line parser. If a CLI is needed, keep it separate and
  have it call `run_local(local=...)`.
<!-- END LOCAL RUNNERS -->

# AGENTS.md

Guidance for AI coding agents working in the **OptionChainAnalytics** repository.

## OSS documentation standard

- Before creating or substantively revising reader-facing documentation, read the
  [shared OSS documentation standard](https://github.com/ArturSepp/ArturSepp/blob/main/docs/documentation_standard.md).
  It owns the common layout, author/date attribution, portable Markdown mathematics,
  references, reproducible figures, and review requirements.
- Apply this repository's API, docstring, data, build, and validation conventions alongside
  that guide. Keep package-specific procedures here or in the local documentation supplement;
  update common rules in the shared guide instead of maintaining another copy.
- Linking the standard does not mark legacy pages migrated or reviewed. Preserve explicit
  pending work and record checks actually performed.
- Every human-authored reader page, including the README, contribution and example guides,
  release instructions and community policies, uses the linked Artur Sepp author/date header
  followed by the repository and software-citation block shown in `docs/schema.md`. Link to
  `https://github.com/ArturSepp/OptionChainAnalytics` and its `blob/main/CITATION.cff` file using
  ordinary Markdown links. Preserve upstream policy and third-party attribution.
- Each First recorded date uses that page's earliest verified committer date and links its full
  commit SHA, following renames and earlier source formats. Confirm that the commit contains
  the source. A new uncommitted page keeps the author-only byline until commit evidence exists.

## Project overview

`option-chain-analytics` provides point-in-time option-chain containers, provider-feed
normalisation, historical reconstruction, queries, and visualisation for quantitative research.
The central contract is one long-form `OptionsDataDFs` panel that can reconstruct an auditable
`SlicesChain` at a requested observation time. Provider access, stochastic-volatility models,
strategy backtests, and proprietary datasets remain outside this package.

Distribution name `option-chain-analytics`; import name `option_chain_analytics`. Licensed MIT
(`LICENSE`). Empirical datasets are licensed separately and are not part of the distribution.

## Ecosystem position

This package is one of ten public Python libraries maintained at
[github.com/ArturSepp](https://github.com/ArturSepp). Check the owning package before
adding a capability or copying code between repositories.

| Package | Repository | Purpose |
|---|---|---|
| `qis` | QuantInvestStrats | performance analytics, backtesting, and factsheet reporting |
| `optimalportfolios` | OptimalPortfolios | portfolio construction and rolling backtesting |
| `factorlasso` | FactorLasso | sparse factor-model estimation |
| `bbg-fetch` | BloombergFetch | Bloomberg data in pandas DataFrames |
| `stochvolmodels` | StochVolModels | stochastic-volatility pricing and calibration |
| `trendfollowing` | TrendFollowingSystems | closed-form trend-following analytics |
| `privateassets` | PrivateAssets | multi-factor PME for private assets |
| `goal-based-allocation` | GoalBasedAllocation | goal-based allocation under regime-switching jump-diffusions |
| `vanilla-option-pricers` | VanillaOptionPricers | Numba-vectorised BSM and Bachelier pricing |
| `option-chain-analytics` | OptionChainAnalytics | point-in-time option-chain data and queries |

Core dependency edges: `optimalportfolios` consumes `qis` and `factorlasso`;
`trendfollowing` and `privateassets` consume `qis`; `stochvolmodels` consumes
`vanilla-option-pricers`; `option-chain-analytics` consumes `qis` and
`vanilla-option-pricers`. The remaining packages have no core stack dependencies.

Optional edges: PrivateAssets' `factors` extra adds `factorlasso`; StochVolModels'
`research` extra adds `qis` and `option-chain-analytics`; OCA's `bloomberg` and `all`
extras add `bbg-fetch`. Core imports must work without optional dependencies.
OCA never imports StochVolModels or the private SigmaStrats consumer. Exact
maintainer-tool exceptions are recorded in `.github/stack-policy.json`; they do
not authorise adding those dependencies to core or importing them at package root.

## Repository layout

```
src/option_chain_analytics/
  README.md                source map and public import example
  __init__.py              stable package-root exports
  api.py                   CORE_API names grouped by task
  option_data.py           OptionsDataDFs and point-in-time observation panels
  option_chain.py          expiry slices, SlicesChain, schema enums, and chain queries
  reconstruction.py        exact/previous and scheduled-chain reconstruction
  conventions.py           option-selection and maturity/time conventions
  data/README.md           adapter access, outputs, units and timestamps
  data/cache.py            shared normalized-cache schema and metadata helpers
  data/cboe.py             CBOE SPX/VIX normalization and local cache support
  data/tardis.py           Tardis histories and exact-time EOD cache support
  data/deribit.py          public Deribit fetching and local-history loading
  data/loaders.py          DataSource dispatcher across provider adapters
  data/                    simulated data and optional provider modules
  utils/                   maturity rolls, parity forwards/discounts, numerics, and payoffs
  visuals/                 chain reports and plots
  **/run_local/*_run.py    source-checkout component development runners
tests/                     offline and optional-integration tests
examples/                  repository-only runnable examples
docs/                      Sphinx documentation
tools/                     distribution verification
```

The root `data/`, `resources/`, `agents/`, and `outputs/` directories are ignored. They contain raw
local datasets, normalized reusable caches, agent work products, and generated research output and
are excluded from distributions.

## Commands

```bash
uv sync --locked --group test
uv run --no-sync pytest -q
uv run --locked --only-group lint ruff check .
uv run --no-sync python examples/first_success.py
uv sync --locked --extra docs
uv run --no-sync python -m sphinx -E -W --keep-going -b html docs docs/_build/html
uv build --sdist --clear --out-dir dist
uv build --wheel dist/*.tar.gz --out-dir dist
uv run --no-project python tools/verify_distribution.py dist
```

Install `.[cboe]` for Feather/Parquet CBOE data, or the relevant provider extra (`deribit`,
`bloomberg`, `thetadata`). Supported Python is >= 3.11; CI runs Python 3.11–3.14 under Linux
and Python 3.12 under Windows and macOS. CI also lints, builds the documentation, and verifies
both wheel and source distribution from clean, outside-checkout environments.

## Conventions

- Tests are named `test_*.py` and live in the top-level `tests/` directory.
- Component development diagnostics live beside their owning implementation in the nearest
  `src/option_chain_analytics/**/run_local/<subject>_run.py`. The `run_local` folders intentionally
  have no `__init__.py`; Python 3.10+ treats them as implicit namespace packages for explicit
  `python -m ...` execution. Each runner exposes `Locals` and `run_local(local=...)`.
- Production modules and public `__init__.py` files never import `run_local`, and built
  distributions exclude all development runners.
- Line length is 120 (`ruff`, rules `E`, `F`, `W`). Narrow per-file ignores preserve legacy
  provider/numerical code; do not expand them for new code.
- `SliceColumn` is the canonical option-observation schema. Adapters return every schema column in
  enum order, plus aligned `spot_data` and `ticker` suitable for `OptionsDataDFs(**result)`.
- Observation and expiry timestamps are timezone-aware; normalized timestamps are UTC.
- Volatility is decimal (`0.20` means 20%); time to maturity is in years. Forward, discount,
  contract-size, USD-multiplier, and price conventions must be explicit.
- Provider-only dependencies are imported lazily or inside provider paths. Importing OCA's core or
  using simulated data must not require Bloomberg, Yahoo, Deribit, or other optional services.
- Runnable examples live under root `examples/`, use the public API where possible, and do not
  require private data unless clearly labelled as local diagnostics.
- Every runnable example defines a `Locals` enum and a `run_local(local=...)` dispatcher, with the
  selected default invoked explicitly under the `__main__` guard. Examples remain broader public
  workflows rather than component development runners.
- The package root is the canonical public import path. Use the documented alias
  `import option_chain_analytics as oca`. When adding a name to `CORE_API` in `api.py`,
  write its NumPy-style docstring in the same change.
- Public docstrings use NumPy style. Provider transformations document source timezones, price
  units, and any inferred fields.

## Point-in-time contract

- Exact observation selection is the reconstruction default.
- Scheduled studies may request `time_selection='previous'`; it selects the latest observation at
  or before the requested timestamp and must never select a future row.
- When `previous` selects an earlier observation, the reconstructed chain stores the actual feed
  timestamp as `value_time`, not the requested schedule time.
- Time indexes are sorted before selection. A request before the first observation returns no
  chain rather than borrowing the first future observation.
- Never use a full-sample statistic, backward fill, nearest-neighbour selection, or an end-of-day
  value that was unavailable at the requested time inside a point-in-time path.

## CBOE data and cache contract

- `load_local_cboe_options_data` is the source-specific adapter for the local SPX/VIX fitted-chain
  files.
- Bid/ask IV is always inferred from each row's bid/ask price using its contemporaneous forward,
  discount factor, and time to maturity. There is no switch that permits partially normalized
  CBOE data.
- Source EOD `date` is 16:00 New York time. The SPX dataset is mapped as SPXW with 16:00 PM
  expiry; VIX uses its 09:30 morning SOQ. Both become UTC, and ACT/365 maturity is recomputed.
  These fixed clocks do not encode early-close holidays; never substitute legacy 16:15 `dte`.
- CBOE premiums are index points, with USD multiplier 1 and separate contract size 100.
  New caches label this `index_points`; the schema-3 `usd_per_contract` label is a known
  historical mislabel accepted only with the other full policy/fingerprint checks intact.
- `build_local_cboe_options_cache` writes one Zstandard-compressed Parquet file per underlying:
  `spx_options_oca.parquet` and `vix_options_oca.parquet`. Do not combine the histories or replace
  them with CSV.
- Cache files embed the OCA format/schema version, ticker, creation time, and source-file size and
  modification fingerprint. A stale or incompatible cache is rejected; do not silently accept it.
- Cache creation streams Arrow record batches, writes to a unique temporary file, and atomically
  replaces the target only after success. Preserve this property for large SPX histories.
- Non-invertible quotes produce `NaN` IV under the pricer's bounds policy; one pathological quote
  must not abort normalization of the full history.

## Paths and data licensing

`OCA_DATA_PATH` points to raw provider inputs, `OCA_CACHE_PATH` points to normalized reusable
chains, and `OCA_OUTPUT_PATH` points to generated output. With no override, a source checkout uses
ignored root `data/`, `resources/`, and `outputs/` directories. Default CBOE/Tardis loaders validate
central caches against their separate raw sources; custom provider directories retain co-located
caches. Do not introduce absolute machine paths.

- Never commit vendor data, CBOE source files, normalized caches, credentials, database
  dumps, calibration output, or generated figures.
- Public tests, examples, and visualisations use `generate_simulated_options_data` unless a
  dataset's redistribution terms have been reviewed and recorded.
- Dataset presence on a maintainer workstation is not redistribution permission. Software MIT
  licensing does not license empirical data.
- Do not reintroduce the obsolete AWS PostgreSQL trial-account integration. Local files are the
  empirical research boundary unless a separate provider integration is explicitly approved.

## Constraints — do not do these

- Do not add stochastic-volatility models, calibration objectives, or Monte Carlo simulation;
  those belong in StochVolModels.
- Do not add strategy construction, execution, P&L, or portfolio backtests; those belong in
  SigmaStrats or the relevant strategy package.
- Do not duplicate Black-Scholes/Bachelier prices, Greeks, or implied-volatility solvers; use
  `vanilla-option-pricers`.
- Do not make optional provider packages hard dependencies without approval.
- Do not change timestamp, discount, multiplier, volatility, or option-type conventions merely to
  accommodate one downstream consumer. Resolve convention disagreements at the owning boundary.
- Do not change `NearestStrikeOnGrid.BELOW`/`ABOVE`: BELOW selects the lower grid value and ABOVE
  selects the upper grid value.
- Do not treat Bloomberg BVOL surfaces as observed option prices. Synthetic option mapping remains
  a TODO until maturity rolling and price-generation conventions are implemented and labelled.
- Do not regenerate, weaken, or bypass cache fingerprints to make a stale cache load.

## Repository-specific agent artifacts

<!-- ===== SHARED AGENT CORE (consumer variant) — begin =====
     Generated from SHARED_AGENT_CORE.md in the maintainer's project knowledge. Do not hand-edit
     between these markers — propose the change to the maintainer instead. Variants: builder
     (qis) / consumer / standalone. Centred EW variance from agent core v1.9.
     Last synced 2026-12-29, agent core v1.8; scoped OptionChainAnalytics amendment -->

## Domain invariants

- **EW variances follow one convention.** Centre on the weighted mean at the estimation
  date, normalise the weights by their actual sum and divide the weighted sum of squares
  by `W - Q / W`. The rule covers a variance, a covariance and the residual variance that
  enters a covariance `B F B' + D` built with the same fitted loadings: the loadings
  already carry the noise that the fit absorbed, so a deduction for fitted slopes counts
  it twice. A divisor `W - h` with the weighted hat trace, or an effective-dof divisor,
  estimates the error variance for standard errors and GLS weights only. The centred
  estimate equals `pandas.ewm().var()` and `.cov()`. Subtracting `qis.compute_ewm(x)` from
  `x` and then taking a second moment understates a variance by `(N-1)^2 / (N (N+1))` and
  is not used. Betas and correlations do not depend on the level.
- For demeaned EW estimates in QIS use `qis.compute_ewm_covar_tensor` or
  `qis.compute_ewm_vol` with `mean_adj_type=qis.MeanAdjType.EWMA`, or
  `qis.estimate_rolling_ewma_covar(demean=True)`.
- **No look-ahead in any reconstruction or scheduled research path.** An observation is usable
  only at or after its feed timestamp. Point-in-time selection, maturity rolling, and alignment to
  spot data preserve this boundary.
- Conventions are stated, never implied: timezone, volatility quotation, price units, discount,
  rate/dividend treatment, multiplier, and annualisation. One convention per concept across the
  stack — if two packages disagree, report the bug rather than silently adapting both.
- Normalization is deterministic: identical source rows, package versions, and configuration
  produce identical schema-aligned observations.

## Use the stack before you write it

OCA consumes `qis` for general time-series/visualisation utilities and
`vanilla-option-pricers` for vanilla pricing and IV inversion. Reimplementing an exported
capability is a defect, not a convenience.

- **Never invent a symbol.** Set `$py` to the repository’s Python executable.
  List all declared exports, including names loaded on demand, with
  `& $py -c "import option_chain_analytics; print(option_chain_analytics.__all__)"`.
  For QIS, use `& $py -c "import qis; print(qis.__all__)"`.
  For vanilla pricing and IV inversion, check the re-exports in the initializer located by
  `& $py -c "import vanilla_option_pricers as p; print(getattr(p, '__all__', p.__file__))"`.
- If a required symbol is absent, say so. Never invent a sibling-package function or keyword.
- OCA is an upstream data layer for StochVolModels and SigmaStrats. Never import either downstream
  package into OCA or move their calibration/backtest logic here.
- If reimplementation is genuinely unavoidable, name the rejected stack symbol and reason in a
  comment immediately above the definition.

## Verification loop

- Plan → patch → verify. Name the verification command and result when proposing a patch.
- Prove a defect test fails before trusting that it passes: reintroduce the defect, observe the
  failure, then restore the correction.
- A second pass is mandatory where code can be numerically or temporally wrong while running
  clean. Point-in-time changes need boundary tests proving no future selection. IV or pricing
  changes need comparison to `vanilla-option-pricers` or parity/reference prices. Cache changes
  need a real Feather-to-Parquet round trip, filtered read, fingerprint rejection, and row-count
  check where local data is available.

## Escalation and scope

- Stop and propose before proceeding when a change would exceed roughly five files, alter a public
  signature, change the cache schema, or touch a numerical normalization path.
- Never change numerical results, timestamp policy, cache format, random seeds, or simulated values
  unless the change is the request.
- A public-signature change carries a `CHANGELOG.md` entry and a version bump in the same change.
  Removing a keyword accepted through `**kwargs` is a silent break; treat it as breaking.
- Do not refactor beyond the requested scope. Propose the wider change before implementing it.

## Concurrent sessions

More than one agent or session may work on this checkout at the same time, and local cache builds
may also be running.

- Re-read a file from disk immediately before editing it. Never replace a file using stale content.
- Prefer minimal anchored edits. If the current content differs from the expected version, stop and
  reconcile rather than overwriting another session's work.
- Do not delete or overwrite a cache unless the exact target is resolved and an explicit rebuild
  was requested. Cache builders use unique temporary files for concurrency safety.

## Agent-generated artifacts

All agent-generated roadmaps, execution plans, audits, reports, handoffs, and other working
outputs live under the repository-root `agents/` directory, which is local and ignored by Git.
Never create `ROADMAP_*.md`, `Claude outputs/`, `Codex outputs/`, or similar agent-output
artifacts at the repository root. Name feature roadmaps `agents/ROADMAP_<feature>.md`. An
execution request names the file and stage. A stage is complete when its stated verification
command passes; its out-of-scope list is binding.

<!-- ===== SHARED AGENT CORE — end ===== -->

## Release checklist

1. `version` in `pyproject.toml`.
2. `CHANGELOG.md` entry with added/changed/fixed/removed classification and public symbols named.
3. `version` and `date-released` in `CITATION.cff`.
4. Software BibTeX in `README.md`, if it pins a version.
5. `pytest -q`, Ruff, offline first-success, warning-free docs, distribution build, and
   `tools/verify_distribution.py` all pass.

For an authorized publication, commit, tag the exact main-reachable source as
`v<version>`, then verify and publish its wheel/source distribution. Frequent PyPI updates
are supported. A GitHub Release page is optional and created only when requested. Local
builds need no release; development versions on main may be ahead of PyPI. Do not publish
or bump a version for unrelated work.

## Known issues and compatibility surfaces

- OCA 5.0 intentionally removed the historical `chain_loader_from_ts`, `chain_ts`, and `config`
  module paths. New downstream code imports stable symbols from the package root.
- The CBOE loader and normalized public cache builder are `load_local_cboe_options_data` and
  `build_local_cboe_options_cache`.
- The CBOE cache path requires the `cboe` extra (`pyarrow`); cache round-trip tests skip when that
  optional dependency is absent from the test environment.
- Bloomberg BVOL data is a volatility surface input, not yet an OCA option-chain source; synthetic
  prices and maturity rolling remain deliberately unimplemented.
