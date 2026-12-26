"""Generate the deterministic option time-series figures embedded in ``README.md``.

The documentation must remain reproducible without a ThetaData subscription or
redistribution of licensed observations. This script therefore creates a synthetic
point-in-time option panel with OCA's public simulator, reconstructs each daily chain,
applies the same seven-day maturity-roll rule used in the ThetaData tutorial, and
writes the two resulting figures to ``docs/_static/readme``.

Run from the repository root with::

    python tools/generate_readme_figures.py

No network access, local settings, or random generator is used.
"""

from __future__ import annotations

from pathlib import Path

import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import pandas as pd
from matplotlib.figure import Figure

from option_chain_analytics import (
    OptionsDataDFs,
    compute_atm_vol_skew_timeseries,
    create_chain_timeseries,
    generate_simulated_options_history,
)

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
OUTPUT_DIRECTORY = REPOSITORY_ROOT / 'docs' / '_static' / 'readme'


def extract_rolling_metrics(
    options_data: OptionsDataDFs,
    *,
    days_before_roll: int = 7,
    delta: float = 0.25,
) -> pd.DataFrame:
    """Extract ATM volatility and delta skew using a point-in-time maturity roll.

    Parameters
    ----------
    options_data : OptionsDataDFs
        Provider-normalized or simulated option observations.
    days_before_roll : int, default 7
        Minimum calendar days from observation time to selected expiration.
    delta : float, default 0.25
        Absolute call and put delta used for the skew calculation.

    Returns
    -------
    pandas.DataFrame
        ATM volatility, skew, selected expiration, and DTE by observation time.
    """
    chains = create_chain_timeseries(
        options_data=options_data,
        dates_schedule=options_data.get_timeindex(),
        time_selection='exact',
    )
    metrics = compute_atm_vol_skew_timeseries(chains=chains,
                                              days_before_roll=days_before_roll,
                                              delta=delta)
    if metrics.empty:
        raise RuntimeError('the simulated history produced no eligible rolling expiries')
    return metrics[['expiry', 'dte', 'atm_vol', 'skew']].rename(columns={'expiry': 'expiration'})


def _format_time_axis(figure: Figure) -> None:
    """Apply the shared date-axis formatting used by both README figures."""
    axis = figure.axes[0]
    axis.xaxis.set_major_locator(mdates.WeekdayLocator(byweekday=mdates.MO, interval=2))
    axis.xaxis.set_major_formatter(mdates.DateFormatter('%d %b'))
    figure.autofmt_xdate(rotation=0, ha='center')


def plot_atm_volatility(metrics: pd.DataFrame) -> Figure:
    """Plot rolling ATM implied volatility from the extracted metric table."""
    figure, axis = plt.subplots(figsize=(10.5, 4.6), layout='constrained')
    axis.plot(
        metrics.index,
        100.0 * metrics['atm_vol'],
        color='#1f77b4',
        marker='o',
        markersize=3.5,
        linewidth=1.8,
        label='Nearest expiry with DTE ≥ 7',
    )
    axis.set_title('Illustrative rolling ATM implied volatility', loc='left', weight='bold')
    axis.set_xlabel('Synthetic EOD observation date')
    axis.set_ylabel('ATM implied volatility (%)')
    axis.grid(axis='y', alpha=0.25)
    axis.spines[['top', 'right']].set_visible(False)
    axis.legend(frameon=False, loc='best')
    _format_time_axis(figure)
    return figure


def plot_delta_skew(metrics: pd.DataFrame, *, delta: float = 0.25) -> Figure:
    """Plot rolling call-minus-put implied-volatility skew from OCA chains."""
    skew = metrics['skew'].dropna()
    figure, axis = plt.subplots(figsize=(10.5, 4.6), layout='constrained')
    axis.plot(
        skew.index,
        100.0 * skew,
        color='#d97706',
        marker='o',
        markersize=3.5,
        linewidth=1.8,
        label=f'{100.0 * delta:g}-delta call-minus-put slope',
    )
    axis.set_title('Illustrative rolling 25-delta implied-volatility skew', loc='left', weight='bold')
    axis.set_xlabel('Synthetic EOD observation date')
    axis.set_ylabel('Skew (vol points / log-strike)')
    axis.grid(axis='y', alpha=0.25)
    axis.spines[['top', 'right']].set_visible(False)
    axis.legend(frameon=False, loc='best')
    _format_time_axis(figure)
    return figure


def generate_readme_figures(output_directory: Path = OUTPUT_DIRECTORY) -> tuple[Path, Path]:
    """Generate and save both deterministic README chart assets.

    Parameters
    ----------
    output_directory : pathlib.Path, default ``OUTPUT_DIRECTORY``
        Destination for the PNG assets.

    Returns
    -------
    tuple[pathlib.Path, pathlib.Path]
        ATM-volatility and skew image paths, respectively.
    """
    options_data = generate_simulated_options_history()
    metrics = extract_rolling_metrics(options_data)
    output_directory.mkdir(parents=True, exist_ok=True)

    atm_path = output_directory / 'rolling_atm_volatility.png'
    skew_path = output_directory / 'rolling_25d_skew.png'
    with plt.rc_context({'font.size': 10.5, 'figure.facecolor': 'white', 'axes.facecolor': 'white'}):
        atm_figure = plot_atm_volatility(metrics)
        atm_figure.savefig(atm_path, dpi=160, facecolor='white', metadata={'Software': 'OCA'})
        plt.close(atm_figure)

        skew_figure = plot_delta_skew(metrics)
        skew_figure.savefig(skew_path, dpi=160, facecolor='white', metadata={'Software': 'OCA'})
        plt.close(skew_figure)
    return atm_path, skew_path


if __name__ == '__main__':
    generated_paths = generate_readme_figures()
    for generated_path in generated_paths:
        print(generated_path)
