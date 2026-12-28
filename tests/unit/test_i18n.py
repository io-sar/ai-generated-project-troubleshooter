from contextvars import copy_context
from enum import StrEnum
from pathlib import Path
from string import Formatter
from threading import Thread
from typing import Any

import pytest
import yaml

import troubleshooter.i18n
from troubleshooter.domain import codes
from troubleshooter.i18n import Language, current_language, keys, set_language, t, using_language

CATALOG_DIR = Path(troubleshooter.i18n.__file__).parent

CODE_SECTIONS: dict[str, type[StrEnum]] = {
    "project_type": codes.ProjectType,
    "dimension": codes.Dimension,
    "health_label": codes.HealthLabel,
    "escalation": codes.EscalationLevel,
    "raci": codes.RaciCode,
    "input_classification": codes.InputClassification,
    "badge": codes.ReportSource,
    "report_section": codes.ReportSection,
}


def test_returns_text_for_a_key() -> None:
    assert t("app.title") == "AI Project Troubleshooter"


def test_fills_placeholders() -> None:
    assert t("app.version", version="1.2.3") == "Version 1.2.3"


def test_missing_key_names_the_key() -> None:
    with pytest.raises(KeyError, match=r"app\.nope"):
        t("app.nope")


def test_section_key_is_not_text() -> None:
    with pytest.raises(KeyError):
        t("app")


def test_missing_placeholder_fails() -> None:
    with pytest.raises(KeyError, match="version"):
        t("app.version", other="x")


def test_forgotten_placeholder_fails_instead_of_showing_braces() -> None:
    with pytest.raises(KeyError, match="version"):
        t("app.version")


@pytest.mark.parametrize("section", CODE_SECTIONS)
def test_every_code_has_display_text(section: str) -> None:
    missing = {code.value for code in CODE_SECTIONS[section]} - {
        key.removeprefix(f"{section}.") for key in keys() if key.startswith(f"{section}.")
    }
    assert not missing


class _DuplicateKeyLoader(yaml.SafeLoader):
    """Fails on a repeated key, which plain YAML loading silently overwrites."""

    def construct_mapping(self, node: yaml.MappingNode, deep: bool = False) -> dict[Any, Any]:
        seen: set[Any] = set()
        for key_node, _ in node.value:
            key = self.construct_object(key_node, deep=deep)
            assert key not in seen, f"duplicate key {key!r} on line {key_node.start_mark.line + 1}"
            seen.add(key)
        return super().construct_mapping(node, deep=deep)


@pytest.mark.parametrize("catalog", sorted(CATALOG_DIR.glob("*.yaml")), ids=lambda p: p.name)
def test_catalog_has_no_duplicate_keys(catalog: Path) -> None:
    yaml.load(catalog.read_text(encoding="utf-8"), Loader=_DuplicateKeyLoader)  # noqa: S506


def test_code_translates_by_value() -> None:
    assert t(f"health_label.{codes.HealthLabel.AT_RISK}") == "At Risk"
    assert t(f"raci.{codes.RaciCode.ACCOUNTABLE}") == "Accountable"


def in_language(language: Language, key: str, **params: Any) -> str:
    def translate() -> str:
        set_language(language)
        return t(key, **params)

    return copy_context().run(translate)


def raw_texts(language: Language) -> dict[str, str]:
    """Each text of a catalog as written, with its placeholders unfilled."""

    def flatten(node: dict[str, Any], prefix: str = "") -> dict[str, str]:
        flat: dict[str, str] = {}
        for name, value in node.items():
            if isinstance(value, dict):
                flat |= flatten(value, f"{prefix}{name}.")
            else:
                flat[f"{prefix}{name}"] = str(value)
        return flat

    path = CATALOG_DIR / f"{language.value}.yaml"
    return flatten(yaml.safe_load(path.read_text(encoding="utf-8")))


def placeholders(text: str) -> list[tuple[str, str | None]]:
    return sorted((name, spec) for _, name, spec, _ in Formatter().parse(text) if name)


def test_every_language_has_the_same_keys() -> None:
    assert keys(Language.EL) == keys(Language.EN)


def test_every_language_has_the_same_placeholders() -> None:
    english, greek = raw_texts(Language.EN), raw_texts(Language.EL)

    different = [key for key in english if placeholders(english[key]) != placeholders(greek[key])]

    assert not different


def test_no_text_is_empty() -> None:
    assert all(text.strip() for language in Language for text in raw_texts(language).values())


def test_text_follows_the_set_language() -> None:
    assert in_language(Language.EL, "analyze.button") == "Ανάλυση"
    assert in_language(Language.EN, "analyze.button") == "Analyze"


def test_missing_key_is_reported_in_greek_too() -> None:
    with pytest.raises(KeyError, match=r"app\.nope"):
        in_language(Language.EL, "app.nope")


def test_numbers_follow_the_language() -> None:
    counts = {"input": 1234567, "output": 89}
    assert in_language(Language.EN, "hood.token_counts", **counts).startswith("1,234,567 ")
    assert in_language(Language.EL, "hood.token_counts", **counts).startswith("1.234.567 ")
    assert "2.7 " in in_language(Language.EN, "hood.latency_diagnose_only", diagnose=2.71)
    assert "2,7 " in in_language(Language.EL, "hood.latency_diagnose_only", diagnose=2.71)


def test_text_values_keep_their_punctuation_in_greek() -> None:
    shown = in_language(Language.EL, "app.version", version="1.0.0,x")
    assert shown.endswith("1.0.0,x")


def test_a_language_set_in_one_thread_does_not_reach_another() -> None:
    thread = Thread(target=set_language, args=(Language.EL,))
    thread.start()
    thread.join()

    assert current_language() is Language.EN


def test_using_language_restores_the_one_before_even_after_an_error() -> None:
    with pytest.raises(ValueError, match="stop"), using_language(Language.EL):
        assert t("analyze.button") == "Ανάλυση"
        raise ValueError("stop")

    assert current_language() is Language.EN
