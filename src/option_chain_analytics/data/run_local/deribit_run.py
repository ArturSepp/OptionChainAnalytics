"""Run local Deribit path, update, and history-loading diagnostics."""

from enum import Enum

import pandas as pd

from option_chain_analytics.data.deribit import (
    get_deribit_appended_file_path,
    update_deribit_options_data,
)


class Locals(Enum):
    """Available Deribit development diagnostics."""

    FILE_PATH = 1
    UPDATE_OPTIONS_DATA = 2
    LOAD_DERIBIT_OPTIONS_DF = 3
    FETCH_SNAPSHOT = 4


def run_local(local: Locals) -> None:
    """Run the selected local Deribit fetch or loading diagnostic."""
    pd.set_option('display.max_columns', 500)

    if local == Locals.FILE_PATH:
        file_path = get_deribit_appended_file_path(ticker='BTC')
        print(file_path)

    elif local == Locals.UPDATE_OPTIONS_DATA:
        timestamps = update_deribit_options_data()
        print(timestamps)

    elif local == Locals.FETCH_SNAPSHOT:
        from option_chain_analytics import create_chain_at_time, fetch_deribit_options_snapshot

        panel = fetch_deribit_options_snapshot(ticker='BTC')
        chain = create_chain_at_time(options_data=panel,
                                     value_time=panel.get_timeindex()[0])
        if chain is None or not chain.expiry_slices:
            raise ValueError('Snapshot contains no option expiries')
        expiries = sorted(chain.expiry_slices, key=lambda key: chain.expiry_slices[key].expiry_time)
        print(f'rows={len(panel.chain_ts)}')
        print(f'expiries={expiries}')
        print(f'front_atm_vol={chain.get_atm_vol(slice_id=expiries[0])}')

    elif local == Locals.LOAD_DERIBIT_OPTIONS_DF:
        from option_chain_analytics.data.deribit import load_local_deribit_contract_ts_data
        from option_chain_analytics.option_data import OptionsDataDFs
        from option_chain_analytics.reconstruction import create_chain_at_time

        options_data_dfs = OptionsDataDFs(**load_local_deribit_contract_ts_data(ticker='ETH'))
        options_data_dfs.print()
        print(options_data_dfs.chain_ts.columns)
        time_index = options_data_dfs.get_timeindex()
        print(f'time_index={time_index}')

        value_time = pd.Timestamp('2023-10-27 06:20:03.160939+00:00')
        chain = create_chain_at_time(options_data=options_data_dfs, value_time=value_time)
        chain.print_slices_id()


if __name__ == '__main__':
    run_local(local=Locals.LOAD_DERIBIT_OPTIONS_DF)
