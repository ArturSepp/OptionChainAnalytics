"""Run offline guide examples in reading order with one namespace per page."""

from pathlib import Path
import re

import pytest

DOCS = Path(__file__).resolve().parents[1] / 'docs'


@pytest.mark.parametrize('page', ['queries.md', 'schema.md', 'point_in_time.md'])
def test_python_fences(page: str) -> None:
    path = DOCS / page
    text = path.read_text(encoding='utf-8')
    blocks = list(re.finditer(r'^```python[ \t]*\n(.*?)^```[ \t]*$', text, re.MULTILINE | re.DOTALL))
    assert blocks, f'No Python examples in {page}'
    namespace = {}
    for block in blocks:
        offset = text.count('\n', 0, block.start(1))
        exec(compile('\n' * offset + block.group(1), str(path), 'exec'), namespace)
