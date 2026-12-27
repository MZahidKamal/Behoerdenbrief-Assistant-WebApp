"""Turns chunks and search queries into vectors (RAG §2, MEMORY D-079).

Nothing is cut silently. The content of a chunk always goes to the model whole;
only its header gets shorter when both are too long together. When the model
refuses a text, the error goes to the caller, and the whole source fails with
`embedding_failed`: a source with a missing rule is worse than no source.

There is no fallback model, because vectors of two models cannot be compared.

These functions store nothing. The caller records the tokens (T-184).
"""

import asyncio
import math
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from typing import Final

from app.features.knowledge.constants import EMBEDDING_DIMENSION
from app.features.knowledge.text_chunking import (
    CHARACTERS_PER_TOKEN,
    TextChunk,
    build_chunk_header,
    estimate_token_count,
)
from app.integrations.embeddings.base import (
    MAX_TEXTS_PER_REQUEST,
    MAX_TOKENS_PER_REQUEST,
    MAX_TOKENS_PER_TEXT,
    EmbeddingProvider,
    EmbeddingProviderError,
    EmbeddingProviderUnavailableError,
    EmbeddingRequest,
    EmbeddingResult,
    EmbeddingTaskType,
    EmbeddingText,
)

# Our estimate has 4 characters for each token. Long German words, amounts and
# tables need more tokens than that. With half of the limit, a request is still
# allowed when a token has only 2 characters on average.
MAX_ESTIMATED_TOKENS_PER_REQUEST: Final = MAX_TOKENS_PER_REQUEST // 2

RETRY_PAUSE_SECONDS: Final = 1.0

# The largest number of a real vector is far inside of these limits. Outside of
# them the database would store a zero or refuse the number, because it keeps
# fewer digits than Python.
_SMALLEST_VECTOR_SIZE: Final = 1e-6
_LARGEST_VECTOR_SIZE: Final = 1e6


class EmbeddingAnswerInvalidError(EmbeddingProviderError):
    """The provider gave an answer that does not fit the request.

    It is not temporary: nobody knows which vector belongs to which text, so
    nothing of the answer may be stored.
    """


@dataclass(frozen=True, kw_only=True)
class EmbeddedTexts:
    """The checked vectors of all texts.

    Attributes:
        vectors: One vector of length 1 for each text, in the same order.
        input_tokens: The tokens of all requests, as the provider counted them.
    """

    vectors: tuple[tuple[float, ...], ...] = field(repr=False)
    input_tokens: int


@dataclass(kw_only=True)
class UsedTokens:
    """Counts the tokens while the batches run, also when a later one fails.

    An error has no result, but the provider wants its money for the batches
    before it. The caller keeps this object and reads it after the error.

    Attributes:
        input_tokens: The tokens of all answers until now, also of an answer
            that was refused as wrong.
        are_counts_complete: `False` after a call that gave no count, for
            example because of a time limit. Nobody knows what it cost.
    """

    input_tokens: int = 0
    are_counts_complete: bool = True

    @property
    def has_possible_cost(self) -> bool:
        """Whether a call was started that has cost money, or can have."""
        return self.input_tokens > 0 or not self.are_counts_complete


async def embed_chunks(
    provider: EmbeddingProvider,
    model_name: str,
    chunks: Sequence[TextChunk],
    *,
    authority_name: str,
    source_title: str,
    used_tokens: UsedTokens | None = None,
) -> EmbeddedTexts:
    """Embed the chunks of one source, each with its header (RAG §5.3).

    Args:
        provider: The embedding provider.
        model_name: The embedding model.
        chunks: The chunks in reading order. An empty list makes no call.
        authority_name: The display name of the authority.
        source_title: The title of the knowledge source.
        used_tokens: Gets the tokens of every answer at once, so the caller
            knows them also after an error.

    Returns:
        One vector for each chunk, in the same order, and the tokens.

    Raises:
        EmbeddingProviderUnavailableError: The provider failed twice.
        EmbeddingRequestRefusedError: The provider refused a request, for
            example because a chunk has too many tokens.
        EmbeddingAnswerInvalidError: The answer does not fit the request.
    """
    texts = [
        EmbeddingText(
            text=_add_header(
                chunk.content,
                header=build_chunk_header(
                    authority_name, source_title, chunk.section_title
                ),
                title=source_title,
            ),
            title=source_title,
        )
        for chunk in chunks
    ]
    return await _embed(
        provider,
        model_name,
        EmbeddingTaskType.RETRIEVAL_DOCUMENT,
        texts,
        used_tokens or UsedTokens(),
    )


async def embed_queries(
    provider: EmbeddingProvider,
    model_name: str,
    queries: Sequence[str],
    *,
    used_tokens: UsedTokens | None = None,
) -> EmbeddedTexts:
    """Embed the search queries of one letter (RAG §6.1).

    Args:
        provider: The embedding provider.
        model_name: The embedding model. It must be the one of the chunks.
        queries: The checked queries. An empty list makes no call.
        used_tokens: Gets the tokens of every answer at once, so the caller
            knows them also after an error.

    Returns:
        One vector for each query, in the same order, and the tokens.

    Raises:
        ValueError: A query is empty. That is a mistake of the caller.
        EmbeddingProviderUnavailableError: The provider failed twice.
        EmbeddingRequestRefusedError: The provider refused a request.
        EmbeddingAnswerInvalidError: The answer does not fit the request.
    """
    texts = [EmbeddingText(text=query) for query in queries]
    return await _embed(
        provider,
        model_name,
        EmbeddingTaskType.RETRIEVAL_QUERY,
        texts,
        used_tokens or UsedTokens(),
    )


async def _embed(
    provider: EmbeddingProvider,
    model_name: str,
    task_type: EmbeddingTaskType,
    texts: Sequence[EmbeddingText],
    used_tokens: UsedTokens,
) -> EmbeddedTexts:
    vectors: list[tuple[float, ...]] = []
    tokens_before = used_tokens.input_tokens
    for batch in _build_batches(texts):
        request = EmbeddingRequest(task_type=task_type, texts=batch)
        result = await _send_request(provider, model_name, request, used_tokens)
        # Count before the check: a wrong answer was paid too. A negative
        # number is wrong itself, so it never makes the sum smaller.
        used_tokens.input_tokens += max(result.input_tokens, 0)
        if result.input_tokens < 1:
            used_tokens.are_counts_complete = False
        _check_answer(request, result)
        vectors += [_normalize(vector) for vector in result.vectors]
    return EmbeddedTexts(
        vectors=tuple(vectors),
        input_tokens=used_tokens.input_tokens - tokens_before,
    )


def _add_header(content: str, *, header: str, title: str) -> str:
    free_tokens = (
        MAX_TOKENS_PER_TEXT
        - estimate_token_count(content)
        - estimate_token_count(title)
    )
    # One character is the line break between header and content.
    header = _shorten_header(header, free_tokens * CHARACTERS_PER_TOKEN - 1)
    return f"{header}\n{content}" if header else content


def _shorten_header(header: str, max_length: int) -> str:
    if len(header) <= max_length:
        return header
    if max_length < 2:
        # Not even one letter fits before the "…".
        return ""
    start = header[: max_length - 1]
    return f"{start.rpartition(' ')[0] or start}…"


def _build_batches(
    texts: Sequence[EmbeddingText],
) -> Iterator[tuple[EmbeddingText, ...]]:
    batch: list[EmbeddingText] = []
    batch_tokens = 0
    for text in texts:
        # The model reads the title too.
        tokens = estimate_token_count(text.text) + estimate_token_count(
            text.title or ""
        )
        if batch and (
            len(batch) == MAX_TEXTS_PER_REQUEST
            or batch_tokens + tokens > MAX_ESTIMATED_TOKENS_PER_REQUEST
        ):
            yield tuple(batch)
            batch = []
            batch_tokens = 0
        batch.append(text)
        batch_tokens += tokens
    if batch:
        yield tuple(batch)


async def _send_request(
    provider: EmbeddingProvider,
    model_name: str,
    request: EmbeddingRequest,
    used_tokens: UsedTokens,
) -> EmbeddingResult:
    try:
        return await _call_provider(provider, model_name, request, used_tokens)
    except EmbeddingProviderUnavailableError:
        # Only this error is temporary. Every other one goes to the caller.
        pass
    await asyncio.sleep(RETRY_PAUSE_SECONDS)
    return await _call_provider(provider, model_name, request, used_tokens)


async def _call_provider(
    provider: EmbeddingProvider,
    model_name: str,
    request: EmbeddingRequest,
    used_tokens: UsedTokens,
) -> EmbeddingResult:
    try:
        return await provider.embed_texts(request, model_name)
    except Exception, asyncio.CancelledError:
        # The call was started, so it can have cost money. Without an answer
        # there is no count (MEMORY D-343).
        used_tokens.are_counts_complete = False
        raise


def _check_answer(request: EmbeddingRequest, result: EmbeddingResult) -> None:
    if (
        len(result.vectors) != len(request.texts)
        or result.input_tokens < 1
        or not all(_is_usable(vector) for vector in result.vectors)
    ):
        raise EmbeddingAnswerInvalidError("The embeddings do not fit the request.")


def _normalize(vector: Sequence[float]) -> tuple[float, ...]:
    # The model gives 768 of its 3,072 numbers, and these are shorter than 1
    # together. Only the direction has a meaning, so every vector gets the
    # length 1. The check before has refused a vector of zeros.
    length = math.hypot(*vector)
    return tuple(value / length for value in vector)


def _is_usable(vector: Sequence[float]) -> bool:
    if len(vector) != EMBEDDING_DIMENSION or not all(map(math.isfinite, vector)):
        return False
    size = max(abs(value) for value in vector)
    return _SMALLEST_VECTOR_SIZE <= size <= _LARGEST_VECTOR_SIZE
