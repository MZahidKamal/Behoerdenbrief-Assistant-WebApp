"""The provider-independent interface for embeddings.

An embedding model turns a text into a list of numbers, a vector. Texts with a
similar meaning get vectors that point in a similar direction. So the search
finds the right official text, also when it uses other words than the letter.

The model must know what a text is for, because a short question and a long
answer look different. That is the task type.

A text over the limit of the model must fail. The model could also cut it
(`autoTruncate`), but then the end of a rule would be missing in the search,
and nobody would notice. So this interface has no option for it: every
provider turns the cutting off (RAG §2).

No error type of a provider leaves its file (RULES §7). Error messages and log
lines never hold a text or the error text of the provider (RULES §8). A query
can come from a letter, so `repr` hides every text (SECURITY §15).
"""

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Final, Protocol, runtime_checkable

from app.core.exceptions import TemporaryError

# The limits of the model for one request (RAG §2).
MAX_TEXTS_PER_REQUEST: Final = 250
MAX_TOKENS_PER_REQUEST: Final = 20_000
MAX_TOKENS_PER_TEXT: Final = 2_048


class EmbeddingTaskType(StrEnum):
    """What the vectors of a request are for."""

    # A piece of an official text that the search must find.
    RETRIEVAL_DOCUMENT = "RETRIEVAL_DOCUMENT"
    # The words that the search looks for.
    RETRIEVAL_QUERY = "RETRIEVAL_QUERY"


class EmbeddingProviderError(Exception):
    """The base of every error of an embedding."""


class EmbeddingProviderUnavailableError(EmbeddingProviderError, TemporaryError):
    """The provider cannot be reached, is too slow, fails or is too busy.

    Network problems, timeouts, 5xx answers and 429. The same request can
    work a moment later.
    """


class EmbeddingRequestRefusedError(EmbeddingProviderError):
    """The provider does not accept the request itself.

    A wrong key, an unknown model, or a text with too many tokens. The same
    request would be refused again, so it is not temporary.
    """


@dataclass(frozen=True, kw_only=True)
class EmbeddingText:
    """One text that needs a vector.

    Attributes:
        text: The text for the model.
        title: The title of the document that the text comes from. `None` for
            a query.
    """

    text: str = field(repr=False)
    title: str | None = field(default=None, repr=False)

    def __post_init__(self) -> None:
        if not self.text.strip():
            raise ValueError("An empty text has no embedding.")


@dataclass(frozen=True, kw_only=True)
class EmbeddingRequest:
    """One call of an embedding model, without the name of the model.

    Attributes:
        task_type: What the vectors are for.
        texts: The texts. The vectors come back in this order.
    """

    task_type: EmbeddingTaskType
    texts: tuple[EmbeddingText, ...]

    def __post_init__(self) -> None:
        if not 1 <= len(self.texts) <= MAX_TEXTS_PER_REQUEST:
            raise ValueError("The number of texts in a request is wrong.")
        needs_title = self.task_type == EmbeddingTaskType.RETRIEVAL_DOCUMENT
        if any(bool(text.title) != needs_title for text in self.texts):
            raise ValueError("Every document needs a title, and a query has none.")


@dataclass(frozen=True, kw_only=True)
class EmbeddingResult:
    """The answer of an embedding model.

    Attributes:
        vectors: One vector for each text, in the order of the request. Nobody
            has checked them yet; `features/knowledge/embedding.py` does it.
        input_tokens: The tokens that the model really read, not our estimate.
    """

    vectors: tuple[tuple[float, ...], ...] = field(repr=False)
    input_tokens: int


@runtime_checkable
class EmbeddingProvider(Protocol):
    """What the backend needs from an embedding provider."""

    async def embed_texts(
        self, request: EmbeddingRequest, model_name: str
    ) -> EmbeddingResult:
        """Send one request to a model and wait for its vectors.

        The provider has its own time limit and never lets the model cut a
        text.

        Args:
            request: The texts and what they are for.
            model_name: The model of this provider that must answer.

        Returns:
            The vectors and the token count of the provider.

        Raises:
            EmbeddingProviderUnavailableError: The provider cannot answer now.
            EmbeddingRequestRefusedError: The provider does not accept the
                request, for example because a text is too long.
        """
        ...
