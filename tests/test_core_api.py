"""Check package-root contracts and NumPy-style documentation against live signatures."""

from collections import Counter
from dataclasses import fields, is_dataclass
from enum import Enum
import inspect
from pathlib import Path
import re
from collections.abc import Callable

import pytest

import option_chain_analytics as oca
from option_chain_analytics.api import CORE_API

NAMES = [name for group in CORE_API.values() for name in group]
QUERY_CLASSES = (oca.ExpirySlice, oca.SlicesChain, oca.OptionsDataDFs)


def _section(doc: str, heading: str) -> str:
    """Extract a non-empty NumPy section up to the next underlined heading."""
    parts = re.split(r'^([^\n]+)\n-{3,}\s*$', doc, flags=re.MULTILINE)
    for name, body in zip(parts[1::2], parts[2::2], strict=True):
        if name == heading:
            return body.strip()
    return ''


def _names(section: str) -> Counter[str]:
    """Collect single, grouped and variadic names without their types."""
    return Counter(name.strip() for line in section.splitlines() if line and not line[0].isspace()
                   for name in line.partition(' : ')[0].split(','))


def _check_signature(function: Callable, doc: str, method: bool = False) -> None:
    """Compare documented parameters with the bound or unbound signature."""
    expected = []
    for param in inspect.signature(function).parameters.values():
        if method and param.name in ('self', 'cls'):
            continue
        prefix = {param.VAR_KEYWORD: '**', param.VAR_POSITIONAL: '*'}.get(param.kind, '')
        expected.append(prefix + param.name)
    parameters = _section(doc, 'Parameters')
    if expected or not method:
        assert parameters, function.__qualname__
    assert _names(parameters) == Counter(expected), function.__qualname__


def test_core_exports() -> None:
    assert tuple(CORE_API) == ('load', 'reconstruct', 'query', 'roll', 'diagnose', 'report')
    assert len(NAMES) == len(set(NAMES))
    for name in NAMES:
        assert oca.__all__.count(name) == 1
        assert getattr(oca, name) is not None


@pytest.mark.parametrize('name', NAMES)
def test_core_documentation(name: str) -> None:
    symbol = getattr(oca, name)
    assert symbol.__doc__ and symbol.__doc__.strip()
    doc = inspect.cleandoc(symbol.__doc__)
    if inspect.isfunction(symbol):
        _check_signature(symbol, doc)
        assert _section(doc, 'Returns')
    elif is_dataclass(symbol):
        section = _section(doc, 'Attributes') or _section(doc, 'Parameters')
        assert {field.name for field in fields(symbol)} <= set(_names(section))
    else:
        assert inspect.isclass(symbol) and issubclass(symbol, Enum)


@pytest.mark.parametrize('cls', QUERY_CLASSES)
def test_query_methods(cls: type) -> None:
    for name, method in inspect.getmembers(cls, predicate=inspect.isroutine):
        if name.startswith('_'):
            continue
        assert method.__doc__ and method.__doc__.strip(), f'{cls.__name__}.{name}'
        _check_signature(method, inspect.cleandoc(method.__doc__), method=True)


def test_api_page_covers_core_names() -> None:
    page = (Path(__file__).resolve().parents[1] / 'docs' / 'api.md').read_text(encoding='utf-8')
    documented = re.findall(r'^\.\. auto(?:class|function):: (\w+)$', page, re.MULTILINE)
    assert documented == NAMES
