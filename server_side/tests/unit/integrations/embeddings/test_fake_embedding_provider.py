"""Unit tests: the embedding interface and its fake (RAG §2, MEMORY D-079).

All texts are invented.
"""

import itertools
import json
import math
import subprocess
import sys

import allure
import pytest

from app.core.exceptions import TemporaryError
from app.features.knowledge.constants import EMBEDDING_DIMENSION
from app.integrations.embeddings.base import (
    MAX_TEXTS_PER_REQUEST,
    MAX_TOKENS_PER_REQUEST,
    MAX_TOKENS_PER_TEXT,
    EmbeddingProvider,
    EmbeddingProviderUnavailableError,
    EmbeddingRequest,
    EmbeddingRequestRefusedError,
    EmbeddingResult,
    EmbeddingTaskType,
    EmbeddingText,
)
from app.integrations.embeddings.fake import FakeEmbeddingProvider, build_fake_vector

pytestmark = [allure.feature("knowledge")]

EMBEDDING_STORY = "RAG §2"
MODEL_NAME = "invented-embedding-model"


def _build_query_request(*queries: str) -> EmbeddingRequest:
    return EmbeddingRequest(
        task_type=EmbeddingTaskType.RETRIEVAL_QUERY,
        texts=tuple(EmbeddingText(text=query) for query in queries),
    )


def _compare(first_text: str, second_text: str) -> float:
    # Both vectors have length 1, so this is the cosine similarity.
    pairs = zip(
        build_fake_vector(first_text), build_fake_vector(second_text), strict=True
    )
    return sum(first * second for first, second in pairs)


# The interface.


@pytest.mark.parametrize("text", ["", "  \n"])
def test_embedding_text_refuses_an_empty_text(text: str) -> None:
    allure.dynamic.story(EMBEDDING_STORY)

    with pytest.raises(ValueError, match="empty text"):
        EmbeddingText(text=text)


@pytest.mark.parametrize("text_count", [0, MAX_TEXTS_PER_REQUEST + 1])
def test_embedding_request_refuses_a_wrong_number_of_texts(text_count: int) -> None:
    allure.dynamic.story(EMBEDDING_STORY)

    with pytest.raises(ValueError, match="number of texts"):
        _build_query_request(*["Kindergeld"] * text_count)


@pytest.mark.parametrize(
    ("task_type", "title"),
    [
        (EmbeddingTaskType.RETRIEVAL_DOCUMENT, None),
        (EmbeddingTaskType.RETRIEVAL_DOCUMENT, ""),
        (EmbeddingTaskType.RETRIEVAL_QUERY, "Merkblatt"),
    ],
)
def test_embedding_request_refuses_a_wrong_title(
    task_type: EmbeddingTaskType, title: str | None
) -> None:
    allure.dynamic.story(EMBEDDING_STORY)

    with pytest.raises(ValueError, match="needs a title"):
        EmbeddingRequest(
            task_type=task_type, texts=(EmbeddingText(text="Hilfe", title=title),)
        )


def test_embedding_objects_hide_every_text_and_vector() -> None:
    allure.dynamic.story(EMBEDDING_STORY)

    request = EmbeddingRequest(
        task_type=EmbeddingTaskType.RETRIEVAL_DOCUMENT,
        texts=(EmbeddingText(text="Geheimtext", title="Geheimtitel"),),
    )
    result = EmbeddingResult(vectors=((0.125,),), input_tokens=7)

    assert "Geheim" not in repr(request)
    assert "0.125" not in repr(result)
    assert "input_tokens=7" in repr(result)


def test_only_the_unavailable_error_is_temporary() -> None:
    allure.dynamic.story(EMBEDDING_STORY)

    assert issubclass(EmbeddingProviderUnavailableError, TemporaryError)
    assert not issubclass(EmbeddingRequestRefusedError, TemporaryError)


# The fake.


async def test_fake_gives_one_usable_vector_for_each_text() -> None:
    allure.dynamic.story(EMBEDDING_STORY)

    provider = FakeEmbeddingProvider()
    assert isinstance(provider, EmbeddingProvider)
    request = _build_query_request("Kindergeld", "§ 7", "Wohngeld")

    result = await provider.embed_texts(request, MODEL_NAME)

    assert [len(vector) for vector in result.vectors] == [EMBEDDING_DIMENSION] * 3
    assert all(math.isclose(math.hypot(*vector), 1) for vector in result.vectors)
    assert len(set(result.vectors)) == 3
    # 10, 3 and 8 characters, with 3 characters for each token.
    assert result.input_tokens == 4 + 1 + 3
    assert provider.received_requests == [request]
    assert provider.received_model_names == [MODEL_NAME]


def test_fake_gives_the_same_vector_in_another_process() -> None:
    allure.dynamic.story(EMBEDDING_STORY)

    text = "Wie lange bekomme ich Kindergeld für mein Kind?"
    code = (
        "import json, sys\n"
        "from app.integrations.embeddings.fake import build_fake_vector\n"
        "print(json.dumps(build_fake_vector(json.loads(sys.argv[1]))))"
    )

    # `-R` gives `hash()` a random start value in the new process.
    process = subprocess.run(  # noqa: S603
        [sys.executable, "-R", "-c", code, json.dumps(text)],
        capture_output=True,
        text=True,
        check=True,
    )

    assert tuple(json.loads(process.stdout)) == build_fake_vector(text)


SENTENCE_PAIRS = [
    (
        "Kinder können bis zum 25. Geburtstag familienversichert bleiben.",
        "Bis zu welchem Geburtstag bleiben Kinder familienversichert?",
    ),
    (
        "Den Antrag auf Wohngeld stellen Sie bei der Wohngeldbehörde.",
        "Wo kann ich einen Antrag auf Wohngeld stellen?",
    ),
    (
        "Melden Sie sich spätestens drei Monate vorher arbeitssuchend.",
        "Wann muss ich mich arbeitssuchend melden, drei Monate vorher?",
    ),
    (
        "Die Zuzahlung für Medikamente beträgt höchstens zehn Euro.",
        "Wie hoch ist die Zuzahlung für Medikamente höchstens?",
    ),
]


def test_fake_gives_similar_vectors_only_for_similar_texts() -> None:
    allure.dynamic.story(EMBEDDING_STORY)

    for position, (answer, _) in enumerate(SENTENCE_PAIRS):
        similarities = [_compare(answer, question) for _, question in SENTENCE_PAIRS]

        # The limit of the search for a good source is 0.5 (RAG §6.1).
        assert similarities.pop(position) > 0.5
        assert max(similarities) < 0.3


def test_fake_gives_a_vector_when_the_directions_cancel_out() -> None:
    allure.dynamic.story(EMBEDDING_STORY)

    # A word with four letters has two directions. For a few words they are
    # exactly opposite, and the sum would be zero.
    words = ("".join(letters) for letters in itertools.product("abcdefgh", repeat=4))
    vector_starts = (build_fake_vector(word) for word in words)

    assert any(vector == (1.0, *[0.0] * 767) for vector in vector_starts)


@pytest.mark.parametrize(
    "texts",
    [
        # One text over its limit, and many texts over the limit together.
        ["a" * (MAX_TOKENS_PER_TEXT * 3 + 1)],
        ["a" * MAX_TOKENS_PER_TEXT * 3] * (MAX_TOKENS_PER_REQUEST // 2_048 + 1),
    ],
)
async def test_fake_refuses_too_many_tokens(texts: list[str]) -> None:
    allure.dynamic.story(EMBEDDING_STORY)

    with pytest.raises(EmbeddingRequestRefusedError):
        await FakeEmbeddingProvider().embed_texts(
            _build_query_request(*texts), MODEL_NAME
        )


async def test_fake_gives_the_scripted_answers_first() -> None:
    allure.dynamic.story(EMBEDDING_STORY)

    wrong_result = EmbeddingResult(vectors=(), input_tokens=0)
    provider = FakeEmbeddingProvider(
        [None, EmbeddingProviderUnavailableError("busy"), wrong_result]
    )
    request = _build_query_request("Kindergeld")

    first_result = await provider.embed_texts(request, MODEL_NAME)
    with pytest.raises(EmbeddingProviderUnavailableError):
        await provider.embed_texts(request, MODEL_NAME)

    assert await provider.embed_texts(request, MODEL_NAME) is wrong_result
    assert await provider.embed_texts(request, MODEL_NAME) == first_result
    assert provider.received_requests == [request] * 4
