"""Rules about how a sample was recorded."""

from collections.abc import Mapping

from troubleshooter.domain.models import RunInfo


def recorded_with_default_model(run: RunInfo, default_models: Mapping[str, str]) -> bool:
    """Return True when the run used its provider's default model, which is the cheapest.

    Samples recorded this way say so, so a reader knows the drafts come from the
    lowest-cost model, chosen to keep the demo cheap to run.

    Args:
        run: How the sample was recorded.
        default_models: Each offered provider's default model. A setting, so it is passed in.
    """
    return default_models.get(run.provider) == run.model
