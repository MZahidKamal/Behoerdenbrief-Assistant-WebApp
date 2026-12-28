"""Two invented AI tools for tests: one public, one user-scoped (MEMORY D-178).

Each handler writes down what it received, so a test can check the input, the
scope and the resources.
"""

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Literal
from uuid import UUID

from pydantic import Field
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.encryption import EncryptionKeys
from app.core.reply_preview_holder import ReplyPreviewHolder
from app.core.search_rules import SearchRules
from app.integrations.embeddings.fake import FakeEmbeddingProvider
from app.integrations.embeddings.model import EmbeddingModel
from app.integrations.llm.tools import (
    TokenPayer,
    ToolDefinition,
    ToolErrorCode,
    ToolExposure,
    ToolInput,
    ToolOutput,
    ToolResources,
    ToolScope,
    TransactionTokenPayer,
)
from tests.support.encrypted_account_rows import TEST_ENCRYPTION_KEYS
from tests.support.fixed_clock import FixedClock

INVENTED_USER_ID = UUID("0b8f6a52-3c1d-4e7f-9a2b-5d6c7e8f9a0b")
INVENTED_LETTER_ID = UUID("1c9f7b63-4d2e-4f80-8b3c-6e7d8f9a0b1c")
INVENTED_AUTHORITY_ID = UUID("2d0a8c74-5e3f-4a91-9c4d-7f8e9a0b1c2d")
INVENTED_TRANSACTION_ID = UUID("3e1b9d85-6f40-4ba2-8d5e-8a9f0b1c2d3e")

# The invented time of every tool run.
TOOL_TIME = datetime(2026, 6, 1, 12, 0, tzinfo=UTC)

type ReceivedCall = tuple[ToolInput, ToolScope, ToolResources]


class LookUpTopicToolInput(ToolInput):
    """The input of the public dummy tool."""

    topic: str = Field(max_length=100)


class ReadOwnNoteToolInput(ToolInput):
    """The input of the user-scoped dummy tool. It has no field."""


class DummyToolOutput(ToolOutput):
    """The output of both dummy tools."""

    text: str


def create_scope(
    *,
    user_id: UUID | None = INVENTED_USER_ID,
    letter_id: UUID | None = INVENTED_LETTER_ID,
    authority_id: UUID | None = INVENTED_AUTHORITY_ID,
    token_payer: TokenPayer | None = None,
) -> ToolScope:
    """Create the scope of an invented user with an invented letter.

    Args:
        user_id: The user.
        letter_id: The letter.
        authority_id: The authority.
        token_payer: Who pays; `None` for an invented transaction.

    Returns:
        The scope.
    """
    if token_payer is None:
        token_payer = TransactionTokenPayer(transaction_id=INVENTED_TRANSACTION_ID)
    return ToolScope(
        user_id=user_id,
        letter_id=letter_id,
        authority_id=authority_id,
        token_payer=token_payer,
    )


def create_resources(
    *,
    database_session: AsyncSession | None = None,
    session_factory: async_sessionmaker[AsyncSession] | None = None,
    build_embedding_model: Callable[[], EmbeddingModel] | None = None,
    search_results_limit: int = 4,
    encryption_keys: EncryptionKeys | None = TEST_ENCRYPTION_KEYS,
    reply_preview_holder: ReplyPreviewHolder | None = None,
) -> ToolResources:
    """Create the resources of a tool, with a fake for everything.

    Args:
        database_session: The session of the caller; `None` for one without a
            database.
        session_factory: Opens other sessions; `None` for one without a
            database.
        build_embedding_model: Builds the model; `None` for the plain fake.
        search_results_limit: How many chunks a search gives at most.
        encryption_keys: The keys for the texts of a letter; `None` for MCP.
        reply_preview_holder: The preview that a tool can change.

    Returns:
        The resources. Their clock always tells `TOOL_TIME`.
    """
    return ToolResources(
        database_session=database_session or AsyncSession(),
        session_factory=session_factory or async_sessionmaker(),
        clock=FixedClock(TOOL_TIME),
        build_embedding_model=build_embedding_model
        or (
            lambda: EmbeddingModel(
                provider=FakeEmbeddingProvider(),
                provider_name="fake",
                model_name="search-model",
            )
        ),
        search_rules=SearchRules(
            candidates_per_method=20, rrf_k=60, min_similarity=0.5
        ),
        search_results_limit=search_results_limit,
        encryption_keys=encryption_keys,
        reply_preview_holder=reply_preview_holder,
    )


def create_look_up_topic_tool(
    *,
    output: ToolOutput | Literal[ToolErrorCode.NOT_FOUND] | None = None,
    error: Exception | None = None,
    received_calls: list[ReceivedCall] | None = None,
    needs_authority: bool = False,
    runs_again_when_repeated: bool = False,
) -> ToolDefinition[LookUpTopicToolInput]:
    """Create the public dummy tool.

    Args:
        output: What the handler returns; `None` for an invented text.
        error: An error that the handler raises instead.
        received_calls: The list to which the handler adds each call.
        needs_authority: Whether the tool works for the authority of the scope.
        runs_again_when_repeated: Whether the loop runs the same call again.

    Returns:
        A new definition with the name `look_up_topic`.
    """

    async def look_up_topic(
        tool_input: LookUpTopicToolInput,
        scope: ToolScope,
        resources: ToolResources,
    ) -> ToolOutput | Literal[ToolErrorCode.NOT_FOUND]:
        if received_calls is not None:
            received_calls.append((tool_input, scope, resources))
        if error is not None:
            raise error
        return DummyToolOutput(text="Invented rule") if output is None else output

    return ToolDefinition(
        name="look_up_topic",
        description="Look up an invented topic.",
        input_class=LookUpTopicToolInput,
        exposure=ToolExposure.PUBLIC,
        needs_authority=needs_authority,
        runs_again_when_repeated=runs_again_when_repeated,
        handler=look_up_topic,
    )


def create_read_own_note_tool(
    received_calls: list[ReceivedCall] | None = None,
) -> ToolDefinition[ReadOwnNoteToolInput]:
    """Create the user-scoped dummy tool with the name `read_own_note`.

    Args:
        received_calls: The list to which the handler adds each call.

    Returns:
        A new definition.
    """

    async def read_own_note(
        tool_input: ReadOwnNoteToolInput,
        scope: ToolScope,
        resources: ToolResources,
    ) -> DummyToolOutput:
        if received_calls is not None:
            received_calls.append((tool_input, scope, resources))
        return DummyToolOutput(text="Invented note")

    return ToolDefinition(
        name="read_own_note",
        description="Read the invented note of the user.",
        input_class=ReadOwnNoteToolInput,
        exposure=ToolExposure.USER_SCOPED,
        needs_authority=False,
        runs_again_when_repeated=False,
        handler=read_own_note,
    )
