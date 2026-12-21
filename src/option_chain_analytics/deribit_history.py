"""Public types and operations for inverse Deribit history.

Only download_deribit_history contacts a provider. A HistoryRequest identifies
a single bounded public query. Use read_history_inputs for normalized tables
and keep the returned DeribitHistory.provenance alongside the option panel.
"""

from .data.deribit_history.cache import build_deribit_history_cache, load_local_deribit_history
from .data.deribit_history.download import (
    ArchiveError, ProviderError, download_deribit_history, load_deribit_responses,
)
from .data.deribit_history.history import CoverageError, HistoryError, HistoryRequest
from .data.deribit_history.inputs import HistoryInputs, read_history_inputs
from .data.deribit_history.marks import DeribitHistory, reconstruct_deribit_history

__all__ = [
    'ArchiveError', 'CoverageError', 'DeribitHistory', 'HistoryError', 'HistoryInputs',
    'HistoryRequest', 'ProviderError', 'build_deribit_history_cache', 'download_deribit_history',
    'load_deribit_responses', 'load_local_deribit_history', 'read_history_inputs',
    'reconstruct_deribit_history',
]
