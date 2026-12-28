"""UI text catalogs and t(). Imports no other project package.

Fixed values are stored as codes and translated here for display only. Callers build
the key from the code, for example ``t(f"health_label.{label}")``.

The language is a context variable, not a module global, because one server process serves
every visitor. Streamlit runs each visitor's script in its own thread, so setting the
language there can't change it for anyone else.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from enum import StrEnum
from functools import cache
from pathlib import Path
from string import Formatter
from typing import Any

import yaml


class Language(StrEnum):
    """A UI language. Its value is the catalog's file name and the ``lang`` code in links."""

    EN = "en"
    EL = "el"


DEFAULT_LANGUAGE = Language.EN
_language: ContextVar[Language] = ContextVar("ui_language", default=DEFAULT_LANGUAGE)


def set_language(language: Language) -> None:
    """Use `language` for every later `t()` call in this thread's context."""
    _language.set(language)


def current_language() -> Language:
    """Return the language `t()` uses here."""
    return _language.get()


@contextmanager
def using_language(language: Language) -> Iterator[None]:
    """Use `language` inside the ``with`` block, then go back to the one before."""
    token = _language.set(language)
    try:
        yield
    finally:
        _language.reset(token)


def t(key: str, **params: Any) -> str:
    """Return the UI text for a key, with any ``{placeholders}`` filled in.

    Args:
        key: Dotted catalog key, such as ``"app.title"``.
        **params: Values for the placeholders in the text.

    Returns:
        The text in the current language, with numbers written its way.

    Raises:
        KeyError: If the key isn't in the catalog, or a placeholder has no value.
    """
    language = current_language()
    try:
        text = _catalog(language)[key]
    except KeyError:
        raise KeyError(f"Missing UI text key: {key!r} in {language.value}") from None
    return _FORMATTERS[language].format(text, **params)


def keys(language: Language = DEFAULT_LANGUAGE) -> frozenset[str]:
    """Return every key in a language's catalog, for coverage checks."""
    return frozenset(_catalog(language))


class _GreekFormatter(Formatter):
    """Writes numbers the Greek way: 1.234,5 instead of 1,234.5."""

    _SWAP = str.maketrans(",.", ".,")

    def format_field(self, value: Any, format_spec: str) -> str:
        text = str(super().format_field(value, format_spec))
        return text.translate(self._SWAP) if isinstance(value, int | float) else text


_FORMATTERS: dict[Language, Formatter] = {
    Language.EN: Formatter(),
    Language.EL: _GreekFormatter(),
}


@cache
def _catalog(language: Language) -> dict[str, str]:
    # Static app text, the same for every visitor, so caching it is safe.
    path = Path(__file__).with_name(f"{language.value}.yaml")
    with path.open(encoding="utf-8") as file:
        data = yaml.safe_load(file)
    return _flatten(data)


def _flatten(node: dict[str, Any], prefix: str = "") -> dict[str, str]:
    flat: dict[str, str] = {}
    for name, value in node.items():
        key = f"{prefix}{name}"
        if isinstance(value, dict):
            flat.update(_flatten(value, f"{key}."))
        else:
            flat[key] = str(value)
    return flat
