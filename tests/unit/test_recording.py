import pytest

from troubleshooter import config
from troubleshooter.domain.models import RunInfo
from troubleshooter.domain.recording import recorded_with_default_model

from .report_data import run_data

DEFAULTS = {"anthropic": "small", "other": "tiny"}


@pytest.mark.parametrize(
    ("provider", "model", "expected"),
    [
        ("anthropic", "small", True),
        ("anthropic", "large", False),
        ("anthropic", "tiny", False),
        ("retired", "small", False),
    ],
)
def test_only_the_providers_own_default_counts(provider: str, model: str, expected: bool) -> None:
    run = RunInfo.model_validate(run_data() | {"provider": provider, "model": model})

    assert recorded_with_default_model(run, DEFAULTS) is expected


def test_config_names_the_default_model_of_every_provider() -> None:
    assert {p: choice.default for p, choice in config.MODELS.items()} == config.DEFAULT_MODELS
