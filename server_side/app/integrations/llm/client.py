"""The one entry point to the AI models: choose the model and limit the time.

Only services call this client (RULES §7). It does three things:

1. It chooses the model for a step: one model reads the pages of a letter,
   another one does all steps with text (RAG §11).
2. It stops a call that takes too long, so a slow provider never blocks a
   worker.
3. It returns the answer with the names of the provider and the model, because
   `token_usages` stores both.

It makes exactly one call. It does not try again and has no fallback model
yet (T-153).
"""

import asyncio
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from functools import partial
from types import MappingProxyType
from typing import Final

from app.core.config import InvalidSettingsError, Settings
from app.integrations.google_cloud import (
    get_google_cloud_client,
    read_google_cloud_access,
)
from app.integrations.llm.base import (
    LlmProvider,
    LlmProviderUnavailableError,
    LlmRequest,
    LlmResult,
)
from app.integrations.llm.prompt_files import PromptStep
from app.integrations.llm.providers.fake import FakeLlmProvider
from app.integrations.llm.providers.vertex_gemini import VertexGeminiLlmProvider


class LlmModelPurpose(StrEnum):
    """What a model is for. Each purpose has its own setting."""

    # `LLM_MODEL_VISION`: reads images.
    VISION = "vision"
    # `LLM_MODEL_TEXT`: works only with text.
    TEXT = "text"


# Every step has its own line. So a new step gets a model only by a decision,
# and a test fails when its line is missing. `None` means that the step makes
# no model call: the app of the user runs that prompt (RAG §7.10).
MODEL_PURPOSE_BY_PROMPT_STEP: Final[Mapping[PromptStep, LlmModelPurpose | None]] = (
    MappingProxyType(
        {
            PromptStep.LETTER_READING: LlmModelPurpose.VISION,
            PromptStep.TRANSLATION: LlmModelPurpose.TEXT,
            PromptStep.AUTHORITY_RECOGNITION: LlmModelPurpose.TEXT,
            PromptStep.EXPLANATION: LlmModelPurpose.TEXT,
            PromptStep.REPLY_PREVIEW: LlmModelPurpose.TEXT,
            PromptStep.REPLY_CHAT_ANSWER: LlmModelPurpose.TEXT,
            PromptStep.EXPLANATION_CHAT: LlmModelPurpose.TEXT,
            PromptStep.GERMAN_LETTER: LlmModelPurpose.TEXT,
            PromptStep.MCP_EXPLAIN_OFFICIAL_TOPIC: None,
        }
    )
)


@dataclass(frozen=True, kw_only=True)
class LlmClientResult:
    """The answer of a model and who gave it.

    Attributes:
        llm_result: The answer with its token counts. `repr` hides its text.
        provider_name: The provider that answered, for `token_usages`.
        model_name: The model that answered, for `token_usages`.
    """

    llm_result: LlmResult
    provider_name: str
    model_name: str


class LlmClient:
    """Sends the request of one step to the right model."""

    def __init__(
        self,
        *,
        provider: LlmProvider,
        provider_name: str,
        vision_model_name: str,
        text_model_name: str,
        timeout_seconds: float,
    ) -> None:
        self._provider = provider
        self._provider_name = provider_name
        self._model_name_by_purpose = {
            LlmModelPurpose.VISION: vision_model_name,
            LlmModelPurpose.TEXT: text_model_name,
        }
        self._timeout_seconds = timeout_seconds

    async def generate_answer(
        self, prompt_step: PromptStep, request: LlmRequest
    ) -> LlmClientResult:
        """Send one request to the model of the step and wait for its answer.

        A cancellation from outside, for example when the worker stops, is
        passed on. It never becomes an error of the provider.

        Args:
            prompt_step: The step that needs the answer. It decides the model.
            request: The instructions, the data and the settings.

        Returns:
            The answer, also when it is not complete, and who gave it.

        Raises:
            LlmProviderUnavailableError: The provider cannot answer now, or
                the call was longer than the time limit.
            LlmRequestRefusedError: The provider does not accept the request.
            ValueError: The step makes no model call.
        """
        model_purpose = MODEL_PURPOSE_BY_PROMPT_STEP[prompt_step]
        if model_purpose is None:
            raise ValueError(f"The step {prompt_step} makes no model call.")
        model_name = self._model_name_by_purpose[model_purpose]

        # `asyncio.timeout` raises `TimeoutError` only for its own limit. A
        # cancellation from outside stays a `CancelledError`.
        try:
            async with asyncio.timeout(self._timeout_seconds):
                llm_result = await self._provider.generate_answer(request, model_name)
        except TimeoutError:
            # `from None`: the first error can come from deep inside a
            # provider, so its text must not reach a log line (RULES §8).
            raise LlmProviderUnavailableError(
                "The LLM call was longer than its time limit."
            ) from None

        return LlmClientResult(
            llm_result=llm_result,
            provider_name=self._provider_name,
            model_name=model_name,
        )


def build_llm_client(settings: Settings) -> LlmClient:
    """Build the client from the settings.

    The LLM settings are optional at the start of the app, so this function
    checks them.

    Args:
        settings: The app settings.

    Returns:
        The client for the primary models.

    Raises:
        InvalidSettingsError: A needed setting is missing or cannot be used.
            The message names only the variables.
    """
    provider_name = settings.llm_provider
    vision_model_name = settings.llm_model_vision
    text_model_name = settings.llm_model_text
    if provider_name is None or vision_model_name is None or text_model_name is None:
        needed_values = {
            "LLM_PROVIDER": provider_name,
            "LLM_MODEL_VISION": vision_model_name,
            "LLM_MODEL_TEXT": text_model_name,
        }
        missing_names = [name for name, value in needed_values.items() if value is None]
        raise InvalidSettingsError(f"Missing settings: {', '.join(missing_names)}.")

    # Only the real provider needs the settings of Google Cloud.
    provider: LlmProvider = FakeLlmProvider()
    if provider_name == "vertex_gemini":
        access = read_google_cloud_access(settings, settings.google_cloud_location)
        provider = VertexGeminiLlmProvider(
            get_client=partial(get_google_cloud_client, access)
        )

    return LlmClient(
        provider=provider,
        provider_name=provider_name,
        vision_model_name=vision_model_name,
        text_model_name=text_model_name,
        timeout_seconds=settings.llm_timeout_seconds,
    )
