"""A fake LLM provider for tests (ARCHITECTURE §8).

It calls no real model and costs nothing. A test gives it a list of answers,
and each call takes the next one. It has no answer of its own: a test that
needs a letter text brings its own invented text.
"""

from collections import deque
from collections.abc import Iterable

from app.integrations.llm.base import LlmProviderError, LlmRequest, LlmResult


class FakeLlmProvider:
    """The fake provider. It has the method of the interface.

    Attributes:
        received_requests: Every request in the order of the calls, also the
            request of a call that raised an error.
        received_model_names: The model name of every call, in the same order.
    """

    def __init__(
        self, scripted_answers: Iterable[LlmResult | LlmProviderError] = ()
    ) -> None:
        self._remaining_answers = deque(scripted_answers)
        self.received_requests: list[LlmRequest] = []
        self.received_model_names: list[str] = []

    async def generate_answer(self, request: LlmRequest, model_name: str) -> LlmResult:
        """Give the next scripted answer.

        Args:
            request: The request, kept for the test.
            model_name: The model name, kept for the test.

        Returns:
            The next result of the script.

        Raises:
            LlmProviderError: The next entry of the script is this error.
            AssertionError: The script has no entry left. The test must give
                one answer for each expected call.
        """
        self.received_requests.append(request)
        self.received_model_names.append(model_name)

        if not self._remaining_answers:
            raise AssertionError(
                "The fake LLM provider has no answer for call number "
                f"{len(self.received_requests)}. Give it one answer per call."
            )
        next_answer = self._remaining_answers.popleft()
        if isinstance(next_answer, LlmProviderError):
            raise next_answer
        return next_answer
