"""Load option panels through a provider-specific adapter.

``load_options_data`` is the entry point. ``ts_data_loader_wrapper`` returns the
constructor payload for existing callers.

The dispatcher performs lazy imports. Importing the OCA package therefore does
not initialize an authenticated client, access the network, or require optional
provider libraries. Each adapter returns keyword arguments accepted
by :class:`~option_chain_analytics.option_data.OptionsDataDFs`.
"""

from enum import Enum
from typing import Any, Dict

from option_chain_analytics.option_data import OptionsDataDFs


class DataSource(Enum):
    """Select a provider adapter for :func:`ts_data_loader_wrapper`.

    ``TARDIS_LOCAL`` and ``DERIBIT_LOCAL`` load existing local histories;
    ``CBOE_LOCAL`` loads SPX or VIX fitted-chain files or their normalized cache;
    ``THETADATA_EOD`` invokes the optional authenticated EOD adapter; and
    ``TARDIS_EOD_LOCAL`` reads the standardized exact-time daily cache.
    """

    TARDIS_LOCAL = 1
    DERIBIT_LOCAL = 2
    CBOE_LOCAL = 3
    THETADATA_EOD = 4
    TARDIS_EOD_LOCAL = 5


def load_options_data(data_source: DataSource,
                      ticker: str,
                      **kwargs: Any
                      ) -> OptionsDataDFs:
    """Load a provider's observations and aligned spot prices into a panel.

    Parameters
    ----------
    data_source : DataSource
        Provider adapter to call.
    ticker : str
        Symbol or option root understood by the provider.
    **kwargs : Any
        Arguments forwarded unchanged to the adapter, such as date bounds or cache paths.

    Returns
    -------
    OptionsDataDFs
        Normalised panel with provider price units and UTC observation times.
    """
    if not isinstance(data_source, DataSource):
        raise ValueError(f"expected a DataSource member, got {data_source!r}")
    if not isinstance(ticker, str) or not ticker.strip():
        raise ValueError(f"expected a non-empty ticker, got {ticker!r}")
    return OptionsDataDFs(**ts_data_loader_wrapper(data_source=data_source,
                                                   ticker=ticker,
                                                   **kwargs))


def ts_data_loader_wrapper(data_source: DataSource = DataSource.TARDIS_LOCAL,
                           ticker: str = 'BTC',
                           **kwargs
                           ) -> Dict[str, Any]:
    """Dispatch one provider request into ``OptionsDataDFs`` constructor inputs.

    Parameters
    ----------
    data_source : DataSource, default DataSource.TARDIS_LOCAL
        Provider adapter selected for this request.
    ticker : str, default 'BTC'
        Provider symbol or option root.
    **kwargs
        Provider-specific arguments forwarded unchanged to the selected loader,
        such as date bounds, cache paths, expirations, or an injected client.

    Returns
    -------
    dict[str, Any]
        ``chain_ts``, aligned ``spot_data``, and ``ticker`` suitable for
        ``OptionsDataDFs(**result)``.

    Raises
    ------
    NotImplementedError
        If ``data_source`` is not a supported ``DataSource`` member.

    See Also
    --------
    option_chain_analytics.data.cboe.load_local_cboe_options_data
    option_chain_analytics.data.tardis.load_local_tardis_eod_options_data
    option_chain_analytics.data.thetadata.load_thetadata_eod_options_data
    """
    if data_source == DataSource.TARDIS_LOCAL:
        from option_chain_analytics.data.tardis import load_local_tardis_contract_ts_data

        return load_local_tardis_contract_ts_data(ticker=ticker, **kwargs)

    if data_source == DataSource.DERIBIT_LOCAL:
        from option_chain_analytics.data.deribit import load_local_deribit_contract_ts_data

        return load_local_deribit_contract_ts_data(ticker=ticker, **kwargs)

    if data_source == DataSource.CBOE_LOCAL:
        from option_chain_analytics.data.cboe import load_local_cboe_options_data

        return load_local_cboe_options_data(ticker=ticker, **kwargs)

    if data_source == DataSource.THETADATA_EOD:
        from option_chain_analytics.data.thetadata import load_thetadata_eod_options_data

        return load_thetadata_eod_options_data(ticker=ticker, **kwargs)

    if data_source == DataSource.TARDIS_EOD_LOCAL:
        from option_chain_analytics.data.tardis import load_local_tardis_eod_options_data

        return load_local_tardis_eod_options_data(ticker=ticker, **kwargs)

    raise NotImplementedError(f'{data_source}')
