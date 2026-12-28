"""The interface every engine uses to call a model, whatever the provider."""

from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Protocol


class Provider(StrEnum):
    """The model providers the app supports. The codes are the keys of `config.MODELS`.

    Claude is the only provider in v1 (ADR 0006). Another provider is one more member here,
    one adapter and one factory branch.
    """

    ANTHROPIC = "anthropic"


@dataclass(frozen=True)
class Usage:
    """Tokens used by one client's model calls so far, for the run details a visitor sees.

    Attributes:
        input_tokens: Tokens sent, summed over the calls that got an answer.
        output_tokens: Tokens produced, thinking included, summed the same way.
        calls: Model calls that got an answer. Failed calls and key checks aren't counted.
    """

    input_tokens: int = 0
    output_tokens: int = 0
    calls: int = 0


class LLMClient(Protocol):
    """One provider's model, ready to return structured output.

    Engines receive a client and never create one, so tests can pass a fake.
    """

    def complete_structured(
        self, system: str, user: str, schema: dict[str, Any], max_tokens: int
    ) -> dict[str, Any]:
        """Return the model's answer as a JSON object shaped by `schema`.

        Args:
            system: The system prompt.
            user: The user message, with any untrusted text already wrapped in delimiters.
            schema: The JSON Schema of the expected answer, as Pydantic generates it. The
                client adapts it to what its provider supports.
            max_tokens: The most tokens the model may produce, set per stage in `config.py`.

        Returns:
            The parsed JSON object. The caller validates it against its Pydantic model.

        Raises:
            LLMError: The call failed. Its `kind` says why.
            InvalidOutputError: The answer wasn't a JSON object. The caller treats it like
                output that fails validation.
        """
        ...

    def usage(self) -> Usage:
        """Return the tokens this client's model calls have used so far."""
        ...

    def check_access(self) -> None:
        """Confirm the key works and can use this model, without spending credit.

        It can't tell whether the key has credit left: that shows on the first real call.

        Raises:
            LLMError: The key or model can't be used, or the check itself failed. Its
                `kind` says why.
        """
        ...
