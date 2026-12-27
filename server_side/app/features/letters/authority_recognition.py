"""The recognition step: which supported authority wrote the letter (RAG §7.9).

The model gets two tools and asks for the list of authorities itself. The loop
that runs the tools is not here; this module builds the first request and checks
the last answer.

`null` as the authority ends the letter for good: the user cannot start it
again (PRD E-10). So the check is strict about it:

- A missing authority is not the same as `null`.
- An answer without a look at the list is only a guess. It is invalid, also when
  it is `null`, and the caller tries again.

All functions are pure: no database and no call of a model. No log line and no
error holds a text of the letter or of the answer (SECURITY §15).
"""

from collections.abc import Collection, Sequence
from uuid import UUID

from app.features.letters.answer_checks import read_answer_id, tidy_line
from app.features.letters.constants import (
    AUTHORITY_RECOGNITION_MAX_OUTPUT_TOKENS,
    AUTHORITY_RECOGNITION_TEMPERATURE,
    AUTHORITY_RECOGNITION_TOOL_NAMES,
    MAX_RECOGNITION_REASON_CHARACTERS,
    AuthorityRecognitionConfidence,
)
from app.features.letters.schemas import (
    AuthorityRecognitionAnswer,
    AuthorityRecognitionResult,
)
from app.integrations.llm.answers import (
    LlmAnswerInvalidError,
    LlmAnswerProblem,
    build_answer_json_schema,
    parse_llm_answer,
    restore_answer_brackets,
)
from app.integrations.llm.base import (
    LlmRequest,
    LlmResult,
    LlmTextPart,
    LlmThinkingEffort,
    LlmToolDefinition,
    LlmUserMessage,
)
from app.integrations.llm.prompt_building import (
    DataBlockName,
    TextBlock,
    build_user_message_text,
    remove_dangerous_characters,
)
from app.integrations.llm.prompt_files import PromptFile


def build_authority_recognition_request(
    letter_text: str,
    sender_address: str | None,
    tools: Sequence[LlmToolDefinition],
    prompt_file: PromptFile,
) -> LlmRequest:
    """Build the first request that asks which authority wrote a letter.

    Args:
        letter_text: The stored text of all pages.
        sender_address: The address of the sender from the header, or `None`.
            Without one, the message has no such block.
        tools: The definitions of `list_authorities` and `get_authority_details`,
            from the tools of the step `authority_recognition`.
        prompt_file: The loaded prompt of the same step.

    Returns:
        The request. The model may ask for a tool.

    Raises:
        ValueError: The letter has no text, or the tools are not exactly these
            two. Both are mistakes in our code.
    """
    if {tool.name for tool in tools} != AUTHORITY_RECOGNITION_TOOL_NAMES:
        raise ValueError("The recognition needs exactly its two tools.")
    data_blocks = [TextBlock(block_name=DataBlockName.LETTER_TEXT, text=letter_text)]
    # A text with only hidden characters is empty for the model.
    if remove_dangerous_characters(sender_address or "").strip():
        data_blocks.append(
            TextBlock(
                block_name=DataBlockName.SENDER_ADDRESS, text=sender_address or ""
            )
        )
    message_text = build_user_message_text(data_blocks)
    return LlmRequest(
        system_prompt=prompt_file.text,
        messages=(LlmUserMessage(parts=(LlmTextPart(text=message_text),)),),
        answer_json_schema=build_answer_json_schema(AuthorityRecognitionAnswer),
        temperature=AUTHORITY_RECOGNITION_TEMPERATURE,
        max_output_tokens=AUTHORITY_RECOGNITION_MAX_OUTPUT_TOKENS,
        thinking_effort=LlmThinkingEffort.LOW,
        tools=tuple(tools),
        tool_calls_allowed=True,
    )


def read_authority_answer(
    llm_result: LlmResult, listed_authority_ids: Collection[UUID] | None
) -> AuthorityRecognitionResult:
    """Read and check the last answer of the model.

    Args:
        llm_result: What the model gave back after its tool calls.
        listed_authority_ids: The ids that `list_authorities` really returned in
            this run, also when there are none. `None` when the tool never ran
            or gave an error.

    Returns:
        The authority, or none, and how sure the model is.

    Raises:
        LlmAnswerInvalidError: The answer has a wrong form, or one of the checks
            of `check_authority_answer` failed.
    """
    answer = parse_llm_answer(llm_result, AuthorityRecognitionAnswer)
    return check_authority_answer(restore_answer_brackets(answer), listed_authority_ids)


def check_authority_answer(
    answer: AuthorityRecognitionAnswer, listed_authority_ids: Collection[UUID] | None
) -> AuthorityRecognitionResult:
    """Accept only an authority that the model saw in the list.

    Args:
        answer: The answer in its right form.
        listed_authority_ids: The same as in `read_authority_answer`.

    Returns:
        The checked result.

    Raises:
        LlmAnswerInvalidError: The model never saw the list, or its id is no
            UUID or was not in the list.
    """
    # This comes first, so also `null` without the list is refused.
    if listed_authority_ids is None:
        raise LlmAnswerInvalidError(LlmAnswerProblem.TOOL_NOT_USED)

    authority_id: UUID | None = None
    if answer.authority_id is not None:
        authority_id = read_answer_id(answer.authority_id)
        if authority_id is None or authority_id not in listed_authority_ids:
            raise LlmAnswerInvalidError(LlmAnswerProblem.INVENTED_VALUE)

    return AuthorityRecognitionResult(
        authority_id=authority_id,
        confidence_level=_read_confidence(answer.confidence_level),
        reason=tidy_line(
            answer.reason, MAX_RECOGNITION_REASON_CHARACTERS, "recognition.reason"
        ),
    )


def _read_confidence(confidence_text: str | None) -> AuthorityRecognitionConfidence:
    # `LOW` is the careful choice: the app then asks the user to check it.
    try:
        return AuthorityRecognitionConfidence((confidence_text or "").strip().lower())
    except ValueError:
        return AuthorityRecognitionConfidence.LOW
