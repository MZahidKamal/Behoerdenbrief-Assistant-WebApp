"""Unit tests: the Gemini embedding provider (T-149).

The real package of Google builds every request; only the network is fake. All
texts are invented.
"""

import asyncio
from collections.abc import Sequence

import allure
import httpx
import pytest

from app.features.knowledge.constants import EMBEDDING_DIMENSION
from app.features.knowledge.embedding import EmbeddingAnswerInvalidError, embed_queries
from app.integrations.embeddings.base import (
    EmbeddingProvider,
    EmbeddingProviderError,
    EmbeddingProviderUnavailableError,
    EmbeddingRequest,
    EmbeddingRequestRefusedError,
    EmbeddingTaskType,
    EmbeddingText,
)
from app.integrations.embeddings.vertex_gemini import (
    OUTPUT_DIMENSION,
    VertexGeminiEmbeddingProvider,
)
from tests.support.fake_google_cloud import (
    LETTER_TEXT,
    SECRET_MARKER,
    FakeTransport,
    build_error_response,
    create_fake_client,
    read_everything_of,
)

pytestmark = [allure.feature("knowledge")]

EMBEDDING_STORY = "RAG §2"
PRIVACY_STORY = "RULES §8"

MODEL_NAME = "gemini-embedding-001"
VECTOR = [0.5] * 768


def _create_provider(
    transport: httpx.AsyncBaseTransport, timeout_seconds: float = 10
) -> EmbeddingProvider:
    client = create_fake_client(transport, "europe-west4")
    return VertexGeminiEmbeddingProvider(
        get_client=lambda: client.sdk_client, timeout_seconds=timeout_seconds
    )


def _build_answer(text_count: int, *, token_count: int | None = 7) -> httpx.Response:
    # The two forms of the real answer: for one text and for several texts.
    # Both have only one count, for the whole request.
    vector = {"values": VECTOR}
    answer: dict[str, object] = (
        {"embedding": vector}
        if text_count == 1
        else {"embeddings": [vector] * text_count}
    )
    if token_count is not None:
        answer["usageMetadata"] = {"promptTokenCount": token_count}
    return httpx.Response(200, json=answer)


def _build_sent_text(text: str, **settings: object) -> dict[str, object]:
    return {
        "content": {"role": "user", "parts": [{"text": text}]},
        "embedContentConfig": {
            "outputDimensionality": 768,
            "autoTruncate": False,
            **settings,
        },
    }


def _build_queries(*texts: str) -> EmbeddingRequest:
    return EmbeddingRequest(
        task_type=EmbeddingTaskType.RETRIEVAL_QUERY,
        texts=tuple(EmbeddingText(text=text) for text in texts),
    )


def _build_documents(titles: Sequence[str]) -> EmbeddingRequest:
    return EmbeddingRequest(
        task_type=EmbeddingTaskType.RETRIEVAL_DOCUMENT,
        texts=tuple(
            EmbeddingText(text=f"Regel {number}", title=title)
            for number, title in enumerate(titles)
        ),
    )


async def test_provider_sends_documents_with_title_and_never_cuts() -> None:
    allure.dynamic.story(EMBEDDING_STORY)
    transport = FakeTransport([_build_answer(2)])

    result = await _create_provider(transport).embed_texts(
        _build_documents(["Merkblatt", "Merkblatt"]), MODEL_NAME
    )

    # One request for all texts, because each request costs time.
    (request,) = transport.requests
    assert request.url.path.endswith(f"/models/{MODEL_NAME}:batchEmbedContents")
    assert transport.read_sent_body() == {
        "requests": [
            _build_sent_text(
                f"Regel {number}", taskType="RETRIEVAL_DOCUMENT", title="Merkblatt"
            )
            for number in range(2)
        ]
    }
    assert result.vectors == (tuple(VECTOR),) * 2
    # The count of the request, not a count for each text.
    assert result.input_tokens == 7


async def test_provider_sends_queries_without_a_title() -> None:
    allure.dynamic.story(EMBEDDING_STORY)
    transport = FakeTransport([_build_answer(1)])

    result = await _create_provider(transport).embed_texts(
        _build_queries("Frist Widerspruch"), MODEL_NAME
    )

    # A single text goes to another address of the provider.
    (request,) = transport.requests
    assert request.url.path.endswith(f"/models/{MODEL_NAME}:embedContent")
    assert transport.read_sent_body() == _build_sent_text(
        "Frist Widerspruch", taskType="RETRIEVAL_QUERY"
    )
    assert result.vectors == (tuple(VECTOR),)
    assert result.input_tokens == 7


async def test_provider_refuses_documents_with_different_titles() -> None:
    allure.dynamic.story(EMBEDDING_STORY)

    # The package has one title for a request, so one document would be wrong.
    transport = FakeTransport()

    with pytest.raises(ValueError, match="the same title"):
        await _create_provider(transport).embed_texts(
            _build_documents(["Merkblatt", "Gesetz"]), MODEL_NAME
        )
    assert transport.requests == []


def test_provider_asks_for_the_dimension_of_the_database() -> None:
    allure.dynamic.story("DATA_MODEL §6")

    assert OUTPUT_DIMENSION == EMBEDDING_DIMENSION


@pytest.mark.parametrize("text_count", [1, 2])
async def test_a_missing_token_count_is_logged_and_the_answer_is_not_used(
    text_count: int, caplog: pytest.LogCaptureFixture
) -> None:
    allure.dynamic.story("RULES §6")
    answer = _build_answer(text_count, token_count=None)
    provider = _create_provider(FakeTransport([answer]))

    with (
        caplog.at_level("DEBUG", logger="app"),
        pytest.raises(EmbeddingAnswerInvalidError),
    ):
        await embed_queries(provider, MODEL_NAME, ["Frist"] * text_count)

    assert [record.getMessage() for record in caplog.records] == [
        "The embedding provider gave no token count"
    ]


@pytest.mark.parametrize(
    ("answer", "expected_error", "expected_text"),
    [
        (build_error_response(400), EmbeddingRequestRefusedError, "status 400"),
        (build_error_response(403), EmbeddingRequestRefusedError, "status 403"),
        (build_error_response(429), EmbeddingProviderUnavailableError, "status 429"),
        (build_error_response(500), EmbeddingProviderUnavailableError, "status 500"),
        (
            httpx.ConnectError(LETTER_TEXT),
            EmbeddingProviderUnavailableError,
            "ConnectError",
        ),
    ],
    ids=["400", "403", "429", "500", "no_connection"],
)
async def test_provider_raises_our_error_without_a_word_of_the_provider(
    answer: httpx.Response | Exception,
    expected_error: type[EmbeddingProviderError],
    expected_text: str,
) -> None:
    allure.dynamic.story(PRIVACY_STORY)
    transport = FakeTransport([answer, _build_answer(3)])

    with pytest.raises(EmbeddingProviderError) as raised:
        await _create_provider(transport).embed_texts(
            _build_queries(LETTER_TEXT), MODEL_NAME
        )

    assert type(raised.value) is expected_error
    assert expected_text in str(raised.value)
    assert SECRET_MARKER not in read_everything_of(raised.value)
    assert raised.value.__context__ is None
    # The one retry belongs to `features/knowledge/embedding.py`.
    assert len(transport.requests) == 1


async def test_provider_stops_a_call_that_takes_too_long() -> None:
    allure.dynamic.story("RULES §7")

    class SlowTransport(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
            await asyncio.sleep(5)
            return _build_answer(3)

    provider = _create_provider(SlowTransport(), timeout_seconds=0.05)

    with pytest.raises(EmbeddingProviderUnavailableError, match="TimeoutError"):
        await provider.embed_texts(_build_queries("Frist"), MODEL_NAME)
