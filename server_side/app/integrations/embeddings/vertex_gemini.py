"""The Gemini embedding model on Google Cloud (RAG §2).

The model could cut a text that is too long. This provider always turns that
off, so such a text is an error and never a vector with a missing end.
"""

import asyncio
import logging
from collections.abc import Callable
from typing import Final

from google import genai
from google.genai import types

from app.integrations.embeddings.base import (
    EmbeddingProviderUnavailableError,
    EmbeddingRequest,
    EmbeddingRequestRefusedError,
    EmbeddingResult,
)
from app.integrations.google_cloud import describe_failure, is_temporary_failure

# The model can give up to 3,072 numbers. Our database column has 768.
OUTPUT_DIMENSION: Final = 768

logger = logging.getLogger(__name__)


class VertexGeminiEmbeddingProvider:
    """The real provider. It has the method of the interface."""

    def __init__(
        self, get_client: Callable[[], genai.Client], timeout_seconds: float
    ) -> None:
        """Create the provider.

        Args:
            get_client: Gives the client of the running event loop. A client
                cannot be used in two loops.
            timeout_seconds: How long one call may take, its sign-in included.
        """
        self._get_client = get_client
        self._timeout_seconds = timeout_seconds

    async def embed_texts(
        self, request: EmbeddingRequest, model_name: str
    ) -> EmbeddingResult:
        """Send one request to the model and wait for its vectors.

        Args:
            request: The texts and what they are for. One request has only one
                place for a title, so all documents must have the same one.
            model_name: The embedding model.

        Returns:
            The vectors as the model gave them, and the tokens of the whole
            request. The count is 0 when the provider gave none; the check in
            `features/knowledge/embedding.py` refuses such an answer.

        Raises:
            ValueError: The documents have different titles. That is a mistake
                of the caller.
            EmbeddingProviderUnavailableError: The provider cannot answer now.
            EmbeddingRequestRefusedError: The provider does not accept the
                request, for example because a text is too long.
        """
        titles = {text.title for text in request.texts}
        if len(titles) > 1:
            raise ValueError("All texts of a request need the same title.")

        # Our error is raised outside the `except`. So the first error, which
        # can hold a text or the project id, is not tied to it.
        try:
            async with asyncio.timeout(self._timeout_seconds):
                response = await self._get_client().aio.models.embed_content(
                    model=model_name,
                    contents=[text.text for text in request.texts],
                    config=types.EmbedContentConfig(
                        task_type=request.task_type.value,
                        title=titles.pop(),
                        output_dimensionality=OUTPUT_DIMENSION,
                        auto_truncate=False,
                    ),
                )
        except Exception as error:
            is_temporary = is_temporary_failure(error)
            failure = describe_failure(error)
        else:
            return _read_response(response)

        if is_temporary:
            raise EmbeddingProviderUnavailableError(
                f"The embedding provider cannot answer now ({failure})."
            )
        raise EmbeddingRequestRefusedError(
            f"The embedding provider refused the request ({failure})."
        )


def _read_response(response: types.EmbedContentResponse) -> EmbeddingResult:
    # There is one count for the whole request, not one for each text. Nothing
    # is estimated here.
    usage = response.usage_metadata
    input_tokens = usage.prompt_token_count if usage is not None else None
    if input_tokens is None:
        logger.warning("The embedding provider gave no token count")
    return EmbeddingResult(
        vectors=tuple(
            tuple(embedding.values or ()) for embedding in response.embeddings or ()
        ),
        input_tokens=input_tokens or 0,
    )
