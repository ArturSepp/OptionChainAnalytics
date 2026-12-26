"""Keep the two source guides aligned with the modules in their own directories."""

from pathlib import Path
import re

import pytest

PACKAGE = Path(__file__).resolve().parents[1] / 'src' / 'option_chain_analytics'


@pytest.mark.parametrize('folder', [PACKAGE, PACKAGE / 'data'], ids=['package', 'data'])
def test_folder_readme(folder: Path) -> None:
    guide = (folder / 'README.md').read_text(encoding='utf-8')
    modules = {path.name for path in folder.glob('*.py') if path.name != '__init__.py'}
    documented = set(re.findall(r'`(\w+\.py)`', guide))
    assert modules <= documented, sorted(modules - documented)
    if folder == PACKAGE / 'data':
        assert '`deribit_history`' in guide
