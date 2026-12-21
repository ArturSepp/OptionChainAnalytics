"""Public history operations must be lazy and the example must work offline."""

from pathlib import Path
import subprocess
import sys

import pytest

import option_chain_analytics as oca


@pytest.mark.parametrize('name', [
    'download_deribit_history', 'reconstruct_deribit_history',
    'build_deribit_history_cache', 'load_local_deribit_history',
])
def test_history_exports(name):
    from option_chain_analytics import deribit_history
    assert name in oca.__all__
    assert getattr(oca, name) is getattr(deribit_history, name)


def test_history_import_is_lazy_and_simulation_is_offline():
    root = Path(__file__).resolve().parents[1]
    script = """
import runpy
import sys
def offline(event, args):
    if event in ('socket.connect', 'socket.getaddrinfo', 'socket.sendto'):
        raise RuntimeError('network access')
sys.addaudithook(offline)
sys.path.insert(0, sys.argv[1])
import option_chain_analytics as oca
assert 'option_chain_analytics.data.deribit_history.marks' not in sys.modules
# Simulate an installation with no HTTP client available to the downloader.
sys.modules['requests'] = None
from option_chain_analytics.deribit_history import HistoryRequest, load_deribit_responses
assert callable(oca.download_deribit_history)
runpy.run_path(sys.argv[2], run_name='__main__')
"""
    proc = subprocess.run(
        [sys.executable, '-I', '-B', '-c', script, str(root / 'src'), str(root / 'examples/deribit_history.py')],
        capture_output=True, text=True, timeout=180,
    )
    assert proc.returncode == 0, proc.stderr
    assert '8 estimated option rows' in proc.stdout
