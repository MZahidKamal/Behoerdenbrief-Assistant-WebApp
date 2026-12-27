"""Unit tests: chunks and queries become vectors (RAG §2, §5.3, MEMORY D-079).

All texts are invented.
"""

import asyncio
import math
import random
from collections.abc import Sequence

import allure
import pytest

from app.features.knowledge.embedding import (
    MAX_ESTIMATED_TOKENS_PER_REQUEST,
    RETRY_PAUSE_SECONDS,
    EmbeddedTexts,
    EmbeddingAnswerInvalidError,
    UsedTokens,
    embed_chunks,
    embed_queries,
)
from app.features.knowledge.text_chunking import TextChunk, estimate_token_count
from app.integrations.embeddings.base import (
    EmbeddingProvider,
    EmbeddingProviderError,
    EmbeddingProviderUnavailableError,
    EmbeddingRequest,
    EmbeddingRequestRefusedError,
    EmbeddingResult,
    EmbeddingTaskType,
)
from app.integrations.embeddings.fake import (
    FakeEmbeddingProvider,
    build_fake_vector,
    count_fake_tokens,
)

pytestmark = [allure.feature("knowledge")]

EMBEDDING_STORY = "RAG §2"
MODEL_NAME = "invented-embedding-model"
AUTHORITY_NAME = "Amt für Hilfe"
SOURCE_TITLE = "Merkblatt Hilfe"


@pytest.fixture(autouse=True)
def pauses(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """Replace the pause before a retry and record it."""
    recorded_pauses: list[float] = []

    async def record_pause(seconds: float) -> None:
        recorded_pauses.append(seconds)

    monkeypatch.setattr("asyncio.sleep", record_pause)
    return recorded_pauses


def _build_chunk(content: str, section_title: str | None = "Fristen") -> TextChunk:
    return TextChunk(
        content=content,
        section_title=section_title,
        page_number=None,
        token_count=estimate_token_count(content),
        repeated_character_count=0,
    )


async def _embed(
    provider: FakeEmbeddingProvider, chunks: Sequence[TextChunk]
) -> EmbeddedTexts:
    return await embed_chunks(
        provider,
        MODEL_NAME,
        chunks,
        authority_name=AUTHORITY_NAME,
        source_title=SOURCE_TITLE,
    )


def _read_sent_texts(provider: FakeEmbeddingProvider) -> list[str]:
    return [
        text.text for request in provider.received_requests for text in request.texts
    ]


def _build_vector(**changes: float) -> tuple[float, ...]:
    # A normal vector, with other numbers at the start.
    return (*changes.values(), *[0.5] * (768 - len(changes)))


def _assert_vectors_belong_to(
    vectors: Sequence[Sequence[float]], texts: Sequence[str]
) -> None:
    # Our code normalizes the vectors, so the last digit can differ.
    assert len(vectors) == len(texts)
    for vector, text in zip(vectors, texts, strict=True):
        assert vector == pytest.approx(build_fake_vector(text))


# What the model gets.


async def test_embed_chunks_sends_header_content_and_title() -> None:
    allure.dynamic.story(EMBEDDING_STORY)

    provider = FakeEmbeddingProvider()
    chunks = [_build_chunk("Frist: ein Monat."), _build_chunk("Kosten: keine.", None)]

    result = await _embed(provider, chunks)

    texts = [
        "Amt für Hilfe · Merkblatt Hilfe · Fristen\nFrist: ein Monat.",
        "Amt für Hilfe · Merkblatt Hilfe\nKosten: keine.",
    ]
    (request,) = provider.received_requests
    assert request.task_type == EmbeddingTaskType.RETRIEVAL_DOCUMENT
    assert [text.text for text in request.texts] == texts
    assert [text.title for text in request.texts] == [SOURCE_TITLE] * 2
    assert provider.received_model_names == [MODEL_NAME]
    _assert_vectors_belong_to(result.vectors, texts)
    # The number of the provider, not our estimate.
    assert result.input_tokens == sum(map(count_fake_tokens, request.texts))


async def test_embed_queries_sends_queries_without_a_title() -> None:
    allure.dynamic.story(EMBEDDING_STORY)

    provider = FakeEmbeddingProvider()
    queries = ["Frist Widerspruch", "Kindergeld Antrag"]

    result = await embed_queries(provider, MODEL_NAME, queries)

    (request,) = provider.received_requests
    assert request.task_type == EmbeddingTaskType.RETRIEVAL_QUERY
    assert [(text.text, text.title) for text in request.texts] == [
        (query, None) for query in queries
    ]
    _assert_vectors_belong_to(result.vectors, queries)
    assert result.input_tokens == 12


async def test_embedding_makes_no_call_for_an_empty_list() -> None:
    allure.dynamic.story(EMBEDDING_STORY)

    provider = FakeEmbeddingProvider()
    nothing = EmbeddedTexts(vectors=(), input_tokens=0)

    assert await _embed(provider, []) == nothing
    assert await embed_queries(provider, MODEL_NAME, []) == nothing
    assert provider.received_requests == []


async def test_embed_queries_refuses_an_empty_query() -> None:
    allure.dynamic.story(EMBEDDING_STORY)

    provider = FakeEmbeddingProvider()

    with pytest.raises(ValueError, match="empty text"):
        await embed_queries(provider, MODEL_NAME, ["Kindergeld", " "])
    assert provider.received_requests == []


def test_embedded_texts_hide_the_vectors() -> None:
    allure.dynamic.story(EMBEDDING_STORY)

    assert "0.125" not in repr(EmbeddedTexts(vectors=((0.125,),), input_tokens=1))


# The header gives way, the content never does.


async def test_embed_chunks_shortens_only_the_header() -> None:
    allure.dynamic.story(EMBEDDING_STORY)

    # The largest chunk that the settings allow, with 148 tokens left.
    content = "Wort " * 1519 + "Ende."
    assert estimate_token_count(content) == 1900
    provider = FakeEmbeddingProvider([EmbeddingResult(vectors=(), input_tokens=1)])

    with pytest.raises(EmbeddingAnswerInvalidError):
        await _embed(provider, [_build_chunk(content, "Sehr langer Titel " * 60)])

    ((text,),) = [request.texts for request in provider.received_requests]
    header, _, sent_content = text.text.partition("\n")
    assert sent_content == content
    assert header.startswith("Amt für Hilfe · Merkblatt Hilfe · Sehr langer Titel")
    assert header.endswith("…")
    used_tokens = estimate_token_count(text.text) + estimate_token_count(SOURCE_TITLE)
    assert 2040 < used_tokens <= 2048


async def test_embed_chunks_cuts_a_header_without_spaces() -> None:
    allure.dynamic.story(EMBEDDING_STORY)

    provider = FakeEmbeddingProvider([EmbeddingResult(vectors=(), input_tokens=1)])

    with pytest.raises(EmbeddingAnswerInvalidError):
        await embed_chunks(
            provider,
            MODEL_NAME,
            [_build_chunk("a" * 7600, None)],
            authority_name="b" * 2000,
            source_title="Titel",
        )

    # 2,048 tokens without the content (1,900) and the title (2).
    assert _read_sent_texts(provider) == [f"{'b' * 582}…\n{'a' * 7600}"]


@pytest.mark.parametrize("content_length", [8180, 8192, 9000])
async def test_embed_chunks_fails_when_the_content_is_too_long(
    content_length: int,
) -> None:
    allure.dynamic.story(EMBEDDING_STORY)

    provider = FakeEmbeddingProvider()
    content = "a" * content_length

    with pytest.raises(EmbeddingRequestRefusedError):
        await _embed(provider, [_build_chunk("Eins."), _build_chunk(content)])

    # No header, no cut, and no second try.
    assert len(provider.received_requests) == 1
    assert _read_sent_texts(provider)[-1] == content


# The batches.


async def test_embed_chunks_keeps_the_order_over_several_batches() -> None:
    allure.dynamic.story(EMBEDDING_STORY)

    provider = FakeEmbeddingProvider()
    chunks = [_build_chunk(f"Regel {number} gilt.") for number in range(501)]

    result = await _embed(provider, chunks)

    assert [len(request.texts) for request in provider.received_requests] == [
        250,
        250,
        1,
    ]
    header = "Amt für Hilfe · Merkblatt Hilfe · Fristen"
    texts = [f"{header}\nRegel {number} gilt." for number in range(501)]
    _assert_vectors_belong_to(result.vectors, texts)


@pytest.mark.parametrize(("last_length", "batch_sizes"), [(4000, [10]), (4001, [9, 1])])
async def test_queries_are_split_exactly_at_the_token_limit(
    last_length: int, batch_sizes: list[int]
) -> None:
    allure.dynamic.story(EMBEDDING_STORY)

    # Each text has 1,000 estimated tokens, so ten of them reach the limit.
    provider = FakeEmbeddingProvider()
    queries = ["a" * 4000] * 9 + ["b" * last_length]

    await embed_queries(provider, MODEL_NAME, queries)

    assert [len(request.texts) for request in provider.received_requests] == batch_sizes


async def test_batches_count_the_title_too() -> None:
    allure.dynamic.story(EMBEDDING_STORY)

    # The contents with their headers stay under the limit, the titles do not.
    provider = FakeEmbeddingProvider()
    chunks = [_build_chunk("Regel.")] * 100

    await embed_chunks(
        provider, MODEL_NAME, chunks, authority_name="Amt", source_title="T" * 200
    )

    assert [len(request.texts) for request in provider.received_requests] == [94, 6]


async def test_batches_respect_both_limits_for_random_texts() -> None:
    allure.dynamic.story(EMBEDDING_STORY)

    # A fixed seed: the same texts in every run. The first list is empty.
    generator = random.Random(182)  # noqa: S311
    for text_count in [0, 1, *(generator.randint(2, 700) for _ in range(25))]:
        longest = generator.choice([20, 400, 6000])
        queries = [
            f"{number} " + "a" * generator.randint(0, longest)
            for number in range(text_count)
        ]
        provider = FakeEmbeddingProvider()

        result = await embed_queries(provider, MODEL_NAME, queries)

        assert _read_sent_texts(provider) == queries
        assert len(result.vectors) == text_count
        for request in provider.received_requests:
            tokens = [estimate_token_count(text.text) for text in request.texts]
            assert len(tokens) <= 250
            assert sum(tokens) <= MAX_ESTIMATED_TOKENS_PER_REQUEST


def test_batches_leave_room_for_german_texts() -> None:
    allure.dynamic.story(EMBEDDING_STORY)

    # With 2 characters for each real token, the request is still allowed.
    assert MAX_ESTIMATED_TOKENS_PER_REQUEST * 4 / 2 <= 20_000


# The answer.


@pytest.mark.parametrize("scale", [0.59, 1.0, 250.0])
async def test_embedding_gives_every_vector_the_length_1(scale: float) -> None:
    allure.dynamic.story(EMBEDDING_STORY)

    # The real model gives 768 numbers with a length of about 0.59.
    direction = build_fake_vector("Kindergeld")
    answer = EmbeddingResult(
        vectors=(tuple(value * scale for value in direction),), input_tokens=5
    )

    result = await embed_queries(FakeEmbeddingProvider([answer]), MODEL_NAME, ["Eins"])

    # Only the length changes, never the direction.
    assert math.hypot(*result.vectors[0]) == pytest.approx(1)
    assert result.vectors[0] == pytest.approx(direction)


@pytest.mark.parametrize(
    "answer",
    [
        EmbeddingResult(vectors=(_build_vector(),), input_tokens=5),
        EmbeddingResult(vectors=(_build_vector(),) * 3, input_tokens=5),
        EmbeddingResult(vectors=(_build_vector(),) * 2, input_tokens=0),
        *(
            EmbeddingResult(vectors=(_build_vector(), wrong_vector), input_tokens=5)
            for wrong_vector in (
                (),
                (0.5,) * 767,
                (0.5,) * 769,
                (0.0,) * 768,
                # The database would store zeros, or refuse the number.
                (1e-50,) * 768,
                _build_vector(first=1e39),
                _build_vector(first=-1e39),
                _build_vector(first=math.nan),
                _build_vector(first=0.1, second=math.nan),
                _build_vector(first=math.inf),
                _build_vector(first=0.1, second=-math.inf),
            )
        ),
    ],
)
async def test_embedding_refuses_a_wrong_answer(
    answer: EmbeddingResult, pauses: list[float]
) -> None:
    allure.dynamic.story(EMBEDDING_STORY)

    provider = FakeEmbeddingProvider([answer])

    with pytest.raises(EmbeddingAnswerInvalidError):
        await embed_queries(provider, MODEL_NAME, ["Eins", "Zwei"])

    # A wrong answer is not temporary, so there is no second call.
    assert len(provider.received_requests) == 1
    assert pauses == []


async def test_embedding_checks_the_answer_of_every_batch() -> None:
    allure.dynamic.story(EMBEDDING_STORY)

    wrong_answer = EmbeddingResult(vectors=(_build_vector(),) * 2, input_tokens=5)
    provider = FakeEmbeddingProvider([None, wrong_answer])

    with pytest.raises(EmbeddingAnswerInvalidError):
        await embed_queries(provider, MODEL_NAME, ["Eins"] * 251)
    assert len(provider.received_requests) == 2


# Errors of the provider.


async def test_embedding_tries_again_once_after_a_temporary_error(
    pauses: list[float],
) -> None:
    allure.dynamic.story(EMBEDDING_STORY)

    provider = FakeEmbeddingProvider([EmbeddingProviderUnavailableError("busy")])

    result = await embed_queries(provider, MODEL_NAME, ["Eins"])

    _assert_vectors_belong_to(result.vectors, ["Eins"])
    first_request, second_request = provider.received_requests
    assert first_request == second_request
    assert pauses == [RETRY_PAUSE_SECONDS]


async def test_embedding_gives_up_after_the_second_temporary_error(
    pauses: list[float],
) -> None:
    allure.dynamic.story(EMBEDDING_STORY)

    errors = [EmbeddingProviderUnavailableError(text) for text in ("one", "two")]
    provider = FakeEmbeddingProvider(errors)

    with pytest.raises(EmbeddingProviderUnavailableError, match="two"):
        await embed_queries(provider, MODEL_NAME, ["Eins"])
    assert len(provider.received_requests) == 2
    assert pauses == [RETRY_PAUSE_SECONDS]


async def test_embedding_does_not_repeat_a_refused_request(
    pauses: list[float],
) -> None:
    allure.dynamic.story(EMBEDDING_STORY)

    provider = FakeEmbeddingProvider([EmbeddingRequestRefusedError("too long")])

    with pytest.raises(EmbeddingRequestRefusedError):
        await embed_queries(provider, MODEL_NAME, ["Eins"])
    assert len(provider.received_requests) == 1
    assert pauses == []


@pytest.mark.parametrize(
    ("later_answers", "expected_error", "expected_extra_tokens"),
    [
        ([EmbeddingRequestRefusedError("too long")], EmbeddingRequestRefusedError, 0),
        (
            [EmbeddingProviderUnavailableError("busy")] * 2,
            EmbeddingProviderUnavailableError,
            0,
        ),
        # The provider also wants its money for an answer that we cannot use.
        (
            [EmbeddingResult(vectors=(), input_tokens=5)],
            EmbeddingAnswerInvalidError,
            5,
        ),
        # A wrong number never makes the sum smaller.
        (
            [EmbeddingResult(vectors=(), input_tokens=-5)],
            EmbeddingAnswerInvalidError,
            0,
        ),
    ],
    ids=["refused", "unavailable", "wrong_answer", "negative_tokens"],
)
async def test_embed_chunks_counts_the_paid_tokens_when_a_later_batch_fails(
    later_answers: list[EmbeddingResult | EmbeddingProviderError],
    expected_error: type[EmbeddingProviderError],
    expected_extra_tokens: int,
) -> None:
    allure.dynamic.story("ARCHITECTURE §7.3")

    # Arrange: the first of two batches is good.
    provider = FakeEmbeddingProvider([None, *later_answers])
    used_tokens = UsedTokens()

    # Act
    with pytest.raises(expected_error):
        await embed_chunks(
            provider,
            MODEL_NAME,
            [_build_chunk("Eins")] * 251,
            authority_name=AUTHORITY_NAME,
            source_title=SOURCE_TITLE,
            used_tokens=used_tokens,
        )

    # Assert
    first_batch = provider.received_requests[0]
    assert len(first_batch.texts) == 250
    assert used_tokens.input_tokens == expected_extra_tokens + sum(
        count_fake_tokens(text) for text in first_batch.texts
    )


async def test_embed_queries_counts_the_tokens_of_a_refused_answer() -> None:
    allure.dynamic.story("RAG §6.1")

    provider = FakeEmbeddingProvider([EmbeddingResult(vectors=(), input_tokens=5)])
    used_tokens = UsedTokens()

    with pytest.raises(EmbeddingAnswerInvalidError):
        await embed_queries(provider, MODEL_NAME, ["Eins"], used_tokens=used_tokens)

    assert used_tokens.input_tokens == 5


async def test_embed_queries_adds_its_tokens_to_the_given_counter() -> None:
    allure.dynamic.story("RAG §6.1")

    used_tokens = UsedTokens(input_tokens=100)

    result = await embed_queries(
        FakeEmbeddingProvider(), MODEL_NAME, ["Kindergeld"], used_tokens=used_tokens
    )

    # "Kindergeld" has 10 characters, and the fake counts 3 for each token.
    assert result.input_tokens == 4
    assert used_tokens.input_tokens == 104
    assert used_tokens.are_counts_complete


class _CancelledProvider(FakeEmbeddingProvider):
    async def embed_texts(
        self, request: EmbeddingRequest, model_name: str
    ) -> EmbeddingResult:
        raise asyncio.CancelledError


@pytest.mark.parametrize(
    ("provider", "is_complete"),
    [
        (FakeEmbeddingProvider([EmbeddingResult(vectors=(), input_tokens=1)]), True),
        (FakeEmbeddingProvider([EmbeddingResult(vectors=(), input_tokens=0)]), False),
        (FakeEmbeddingProvider([EmbeddingRequestRefusedError("no")]), False),
        (_CancelledProvider(), False),
    ],
    ids=["count", "no_count", "error", "cancelled"],
)
async def test_embed_queries_marks_a_call_that_gave_no_count(
    provider: EmbeddingProvider, is_complete: bool
) -> None:
    allure.dynamic.story("RAG §6.3: tokens")
    used_tokens = UsedTokens()
    assert not used_tokens.has_possible_cost

    with pytest.raises((EmbeddingProviderError, asyncio.CancelledError)):
        await embed_queries(provider, MODEL_NAME, ["Eins"], used_tokens=used_tokens)

    assert used_tokens.are_counts_complete is is_complete
    assert used_tokens.has_possible_cost
