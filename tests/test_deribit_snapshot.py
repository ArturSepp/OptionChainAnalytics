"""Offline checks for the receipt-time Deribit snapshot and its model fields."""

import sys
from types import SimpleNamespace
from typing import List, Tuple

import numpy as np
import pandas as pd
import pytest
from scipy.stats import norm
import vanilla_option_pricers as vop

import option_chain_analytics as oca
from option_chain_analytics.api import CORE_API
from option_chain_analytics.data import deribit

RECEIPT = pd.Timestamp('2026-12-28 12:00:00', tz='UTC')
INDEX_PRICE = 100000.0
EXPIRIES = {pd.Timestamp('2027-01-08 08:00:00', tz='UTC'): 100200.0,
            pd.Timestamp('2027-01-29 08:00:00', tz='UTC'): 100900.0}
STRIKES = (90000.0, 95000.0, 100000.0, 105000.0, 110000.0)


def synthetic_payload() -> Tuple[List[dict], List[dict]]:
    """Construct two synthetic smiles with coin premium equal to Black value divided by F."""
    instruments, summary = [], []
    creation_ms = int((RECEIPT - pd.Timedelta(milliseconds=500)).timestamp() * 1000)
    for expiry, forward in EXPIRIES.items():
        ttm = (expiry - RECEIPT).total_seconds() / (365.0 * 24 * 3600)
        tag = f"{expiry.day}{expiry.strftime('%b').upper()}{expiry.strftime('%y')}"
        for strike in STRIKES:
            for cp, name in (('C', 'call'), ('P', 'put')):
                x = np.log(strike / forward)
                iv_pct = round(100.0 * (0.50 - 0.30 * x + 0.50 * x * x), 2)
                usd = vop.compute_bsm_vanilla_price(forward=forward,
                                                    strike=strike,
                                                    ttm=ttm,
                                                    vol=iv_pct / 100.0,
                                                    optiontype=cp,
                                                    discfactor=1.0)
                mark = usd / forward
                instrument = f"BTC-{tag}-{int(strike)}-{cp}"
                instruments.append(dict(instrument_name=instrument,
                                        kind='option',
                                        strike=strike,
                                        option_type=name,
                                        contract_size=1.0,
                                        min_trade_amount=0.1,
                                        expiration_timestamp=int(expiry.timestamp() * 1000)))
                summary.append(dict(instrument_name=instrument,
                                    underlying_index=f"BTC-{tag}",
                                    underlying_price=forward,
                                    mark_price=mark,
                                    mark_iv=iv_pct,
                                    bid_price=0.97 * mark,
                                    ask_price=1.03 * mark,
                                    open_interest=10.0,
                                    volume=1.0,
                                    creation_timestamp=creation_ms))
    summary[0]['bid_price'] = None
    summary[3]['ask_price'] = None
    summary[19]['bid_price'] = 0.0
    return instruments, summary


def _panel() -> oca.OptionsDataDFs:
    """Map the synthetic summaries against a deliberately reversed catalogue."""
    instruments, summary = synthetic_payload()
    return deribit.map_deribit_summary_snapshot(instruments=instruments[::-1],
                                               summary=summary,
                                               index_price=INDEX_PRICE,
                                               receipt_time=RECEIPT,
                                               ticker='BTC')


def test_clocks_schema_and_quotes() -> None:
    panel = _panel()
    frame = panel.chain_ts
    assert frame.shape == (20, 28)
    assert list(frame) == [col.value for col in oca.SliceColumn] + ['creation_time']
    assert frame.contract.tolist() == [row['instrument_name'] for row in synthetic_payload()[1]]
    assert frame.exchange_time.eq(RECEIPT).all()
    assert frame.creation_time.eq(RECEIPT - pd.Timedelta(milliseconds=500)).all()
    assert frame.contract_size.eq(1.0).all() and frame.spot_price.eq(INDEX_PRICE).all()
    assert frame.discount.eq(1.0).all() and frame.usd_multiplier.equals(frame.forward_price)
    assert frame.volume.eq(1.0).all() and frame.open_interest.eq(10.0).all()
    assert panel.spot_data.index.tolist() == [RECEIPT]
    assert panel.spot_data.close.tolist() == [INDEX_PRICE]
    assert frame[['bid_size', 'ask_size']].isna().all().all()
    for col in ('bid_price', 'bid_iv'):
        assert frame.loc[frame[col].isna(), 'contract'].tolist() == ['BTC-8JAN27-90000-C', 'BTC-29JAN27-110000-P']
    for col in ('ask_price', 'ask_iv'):
        assert frame.loc[frame[col].isna(), 'contract'].tolist() == ['BTC-8JAN27-95000-P']


def test_model_values() -> None:
    frame = _panel().chain_ts.set_index('contract')
    rows = {
        'BTC-8JAN27-100000-C': [0.02968036529680365, 0.5006, 0.4851283446044277, 0.5160722876840016,
                              0.5264260112342171, 68.71605546607576, -158.76580322915783, 4.606411072225631e-05],
        'BTC-8JAN27-100000-P': [0.02968036529680365, 0.5006, 0.4860014696940771, 0.5151990932657454,
                              -0.47357398876578294, 68.71605546607576, -158.76580322915783, 4.606411072225631e-05],
        'BTC-29JAN27-110000-C': [0.08721461187214612, 0.4778, 0.4706042162770418, 0.484955948829934,
                               0.29411291912136367, 102.67031625974704, -77.05111587786459, 2.4200657731514678e-05],
    }
    fields = ['ttm', 'mark_iv', 'bid_iv', 'ask_iv', 'delta', 'vega', 'theta', 'gamma']
    for name, expected in rows.items():
        for key, value in zip(fields, expected, strict=True):
            tol = 1e-8 if key in ('bid_iv', 'ask_iv') else 1e-10
            assert frame.loc[name, key] == pytest.approx(value, rel=0, abs=tol), key
    sums = {'mark_price': 1.1066776837096108, 'delta': 0.6518208515052638, 'vega': 1572.331013405003,
            'theta': -2027.875911223302, 'gamma': 0.0005797427694637299,
            'bid_iv': 8.704638327633335, 'ask_iv': 10.048414947165398}
    for key, value in sums.items():
        tol = 1e-8 if key in ('bid_iv', 'ask_iv') else 1e-10
        assert frame[key].sum() == pytest.approx(value, rel=0, abs=tol), key


def test_closed_form_greeks_and_bid_repricing() -> None:
    frame = _panel().chain_ts.set_index('contract')
    call = frame.loc['BTC-8JAN27-100000-C']
    forward, vol, root_t = 100200.0, 0.5006, np.sqrt(10.833333333333334 / 365.0)
    d1 = np.log(forward / 100000.0) / (vol * root_t) + 0.5 * vol * root_t
    density = norm.pdf(d1)
    expected = [norm.cdf(d1), 0.01 * forward * density * root_t,
                -forward * density * vol / (2 * root_t) / 365.0, density / (forward * vol * root_t)]
    np.testing.assert_allclose([call.delta, call.vega, call.theta, call.gamma], expected, rtol=0, atol=1e-10)
    put = frame.loc['BTC-29JAN27-95000-P']
    usd = vop.compute_bsm_vanilla_price(forward=put.forward_price,
                                        strike=put.strike,
                                        ttm=put.ttm,
                                        vol=put.bid_iv,
                                        optiontype='P',
                                        discfactor=1.0)
    assert usd / put.forward_price == pytest.approx(put.bid_price, rel=0, abs=1e-12)


def test_reconstruct_and_roll() -> None:
    panel = _panel()
    chain = oca.create_chain_at_time(options_data=panel,
                                     value_time=RECEIPT)
    assert set(chain.expiry_slices) == {'08Jan2027', '29Jan2027'}
    for key, atm, skew in [('08Jan2027', 0.5006, -0.3301964030067118), ('29Jan2027', 0.5027, -0.3139471852375299)]:
        assert chain.get_atm_vol(slice_id=key) == pytest.approx(atm, rel=0, abs=1e-10)
        value = chain.get_skew(slice_id=key,
                               delta=0.25)
        assert value == pytest.approx(skew, rel=0, abs=1e-10)
    roll = oca.compute_atm_vol_skew_timeseries(chains={RECEIPT: chain},
                                              days_before_roll=7)
    assert roll.index.tolist() == [RECEIPT] and roll.expiry_id.tolist() == ['08Jan2027']
    assert roll.dte.iloc[0] == pytest.approx(10.833333333333334, rel=0, abs=1e-10)


def test_mismatched_catalogue_and_clock() -> None:
    instruments, summary = synthetic_payload()
    args = dict(instruments=instruments,
                index_price=INDEX_PRICE,
                receipt_time=RECEIPT)
    with pytest.raises(ValueError, match='instruments=20, summary=19'):
        deribit.map_deribit_summary_snapshot(**args, summary=summary[:-1], ticker='BTC')
    with pytest.raises(ValueError, match='SOL'):
        deribit.map_deribit_summary_snapshot(**args, summary=summary, ticker='SOL')
    with pytest.raises(ValueError, match='SOL'):
        oca.fetch_deribit_options_snapshot(ticker='SOL')
    summary[0]['creation_timestamp'] = int(RECEIPT.timestamp() * 1000) + 1
    with pytest.raises(ValueError, match='creation_time') as future:
        deribit.map_deribit_summary_snapshot(**args, summary=summary, ticker='BTC')
    message = str(future.value)
    assert 'receipt_time' in message and 'local clock' in message
    assert str(RECEIPT + pd.Timedelta(milliseconds=1)) in message
    assert str(RECEIPT) in message

    summary[0]['creation_timestamp'] = int(RECEIPT.timestamp() * 1000)
    deribit.map_deribit_summary_snapshot(**args, summary=summary, ticker='BTC')
    summary[0]['creation_timestamp'] = None
    with pytest.raises(ValueError, match='creation_time') as missing:
        deribit.map_deribit_summary_snapshot(**args, summary=summary, ticker='BTC')
    assert 'local clock' not in str(missing.value)


def test_fetch_order_and_time(monkeypatch: pytest.MonkeyPatch) -> None:
    instruments, summary = synthetic_payload()
    expected = _panel()
    calls = []
    results = iter([instruments, {'index_price': INDEX_PRICE}, summary])

    def record(method: str, params: dict) -> dict:
        calls.append((method, params))
        return {'result': next(results)}

    def now() -> pd.Timestamp:
        calls.append('clock')
        return RECEIPT

    monkeypatch.setattr(deribit, '_snapshot_get', record)
    monkeypatch.setattr(deribit, '_snapshot_utc_now', now)
    monkeypatch.setattr(deribit, '_snapshot_pause', lambda: calls.append('pause'))
    assert oca.fetch_deribit_options_snapshot is oca.data.fetch_deribit_options_snapshot
    assert len(oca.__all__) == 46 and sum(map(len, CORE_API.values())) == 39
    result = oca.fetch_deribit_options_snapshot(ticker='BTC')
    assert calls == [('get_instruments', {'currency': 'BTC', 'kind': 'option', 'expired': 'false'}),
                     'pause', ('get_index_price', {'index_name': 'btc_usd'}), 'pause',
                     ('get_book_summary_by_currency', {'currency': 'BTC', 'kind': 'option'}), 'clock']
    pd.testing.assert_frame_equal(result.chain_ts, expected.chain_ts, check_exact=True)
    pd.testing.assert_frame_equal(result.spot_data, expected.spot_data, check_exact=True)


def test_missing_result_no_retry(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = []
    responses = iter([{'result': []}, {'result': {'index_price': INDEX_PRICE}}, {}])

    def record(method: str, params: dict) -> dict:
        calls.append((method, params))
        return next(responses)

    monkeypatch.setattr(deribit, '_snapshot_get', record)
    monkeypatch.setattr(deribit, '_snapshot_pause', lambda: None)
    with pytest.raises(RuntimeError, match='get_book_summary_by_currency'):
        oca.fetch_deribit_options_snapshot(ticker='ETH')
    assert len(calls) == 3 and calls[1][1] == {'index_name': 'eth_usd'}


def test_transport_errors_and_pacing(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = []

    class Session:
        def __enter__(self) -> 'Session':
            return self

        def __exit__(self, *args: object) -> None:
            pass

        def get(self, **kwargs: object) -> SimpleNamespace:
            assert not hasattr(self, 'trust_env')
            calls.append(kwargs)
            return SimpleNamespace(status_code=302)

    monkeypatch.setitem(sys.modules, 'requests', SimpleNamespace(Session=Session))
    with pytest.raises(RuntimeError, match='get_instruments.*302'):
        oca.fetch_deribit_options_snapshot()
    assert len(calls) == 1 and calls[0]['allow_redirects'] is False
    monkeypatch.setitem(sys.modules, 'requests', None)
    with pytest.raises(ImportError, match='deribit'):
        oca.fetch_deribit_options_snapshot()
    pauses = []
    monkeypatch.setattr(deribit.time, 'sleep', pauses.append)
    deribit._snapshot_pause()
    assert pauses == [1.05]
