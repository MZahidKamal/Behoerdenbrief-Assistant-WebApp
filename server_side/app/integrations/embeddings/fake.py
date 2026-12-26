"""A fake embedding provider for tests (ARCHITECTURE §8).

It calls no real model and costs nothing. It does not understand a text, it
only compares letters: every word and every group of four letters in a word
pushes the vector in a direction of its own. Texts with many equal words get
similar vectors, other texts do not. So a test of the search can work without
a real model.
"""

import math
import re
from collections import deque
from collections.abc import Iterable, Iterator
from hashlib import blake2b
from typing import Final

from app.integrations.embeddings.base import (
    MAX_TOKENS_PER_REQUEST,
    MAX_TOKENS_PER_TEXT,
    EmbeddingProviderError,
    EmbeddingRequest,
    EmbeddingRequestRefusedError,
    EmbeddingResult,
    EmbeddingText,
)

FAKE_DIMENSION: Final = 768
# A real model needs more tokens for German than our estimate of 4 characters
# for each token, so the fake does too.
_CHARACTERS_PER_TOKEN: Final = 3
_WORD: Final = re.compile(r"\w+")
_LETTER_GROUP_LENGTH: Final = 4


class FakeEmbeddingProvider:
    """The fake provider. It has the method of the interface.

    Attributes:
        received_requests: Every request in the order of the calls, also the
            request of a call that raised an error.
        received_model_names: The model name of every call, in the same order.
    """

    def __init__(
        self,
        scripted_answers: Iterable[
            EmbeddingResult | EmbeddingProviderError | None
        ] = (),
    ) -> None:
        """Create the provider.

        Args:
            scripted_answers: What the first calls give, in order: a wrong
                result, an error, or `None` for the normal answer. All later
                calls give the normal answer.
        """
        self._scripted_answers = deque(scripted_answers)
        self.received_requests: list[EmbeddingRequest] = []
        self.received_model_names: list[str] = []

    async def embed_texts(
        self, request: EmbeddingRequest, model_name: str
    ) -> EmbeddingResult:
        """Give a vector for each text, or the next scripted answer.

        Args:
            request: The request, kept for the test.
            model_name: The model name, kept for the test.

        Returns:
            The vectors, always the same for the same text.

        Raises:
            EmbeddingProviderError: The next entry of the script is this error.
            EmbeddingRequestRefusedError: A text or the request has too many
                tokens, as with the real model.
        """
        self.received_requests.append(request)
        self.received_model_names.append(model_name)

        answer = self._scripted_answers.popleft() if self._scripted_answers else None
        if isinstance(answer, EmbeddingProviderError):
            raise answer
        if answer is not None:
            return answer

        token_counts = [count_fake_tokens(text) for text in request.texts]
        if (
            max(token_counts) > MAX_TOKENS_PER_TEXT
            or sum(token_counts) > MAX_TOKENS_PER_REQUEST
        ):
            raise EmbeddingRequestRefusedError("The request has too many tokens.")
        return EmbeddingResult(
            vectors=tuple(build_fake_vector(text.text) for text in request.texts),
            input_tokens=sum(token_counts),
        )


def count_fake_tokens(text: EmbeddingText) -> int:
    """Count the tokens of a text as the fake model does.

    Args:
        text: The text with its title.

    Returns:
        The characters of text and title divided by 3, rounded up.
    """
    character_count = len(text.text) + len(text.title or "")
    return -(-character_count // _CHARACTERS_PER_TOKEN)


def build_fake_vector(text: str) -> tuple[float, ...]:
    """Build the vector of a text.

    Args:
        text: Any text that is not empty.

    Returns:
        A vector of length 1. It is the same in every process, because it does
        not use `hash()`, which Python starts with another value each time.
    """
    vector = [0.0] * FAKE_DIMENSION
    for feature in _iterate_features(text):
        digest = blake2b(feature.encode("utf-8", "surrogatepass"), digest_size=8)
        number = int.from_bytes(digest.digest(), "big")
        vector[number % FAKE_DIMENSION] += 1.0 if number >> 63 else -1.0
    length = math.sqrt(sum(value * value for value in vector))
    # Two directions can cancel each other out in a very short text.
    if length == 0:
        vector[0] = length = 1.0
    return tuple(value / length for value in vector)


def _iterate_features(text: str) -> Iterator[str]:
    # Short words such as "der" and "ist" are in every text and say nothing.
    words = [word for word in _WORD.findall(text.lower()) if len(word) > 3]
    if not words:
        yield text
    for word in words:
        yield f"word {word}"
        for start in range(len(word) - _LETTER_GROUP_LENGTH + 1):
            yield word[start : start + _LETTER_GROUP_LENGTH]
