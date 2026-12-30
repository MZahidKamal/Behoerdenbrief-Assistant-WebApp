"""Load the versioned prompt files (RAG §7.1).

A prompt file holds the fixed instructions of one step, the system prompt. The
name is `<step>_v<number>.md`. A changed prompt is a new file with the next
number, so old and new versions can be compared.

The folder is `prompts/`. A file there has no letter text and no placeholders.
Only the prompt for MCP clients has two, and `app/mcp_server/topic_prompt.py`
fills them.
"""

from dataclasses import dataclass, field
from enum import StrEnum
from functools import cache
from pathlib import Path
from typing import Final

PROMPT_FILES_DIRECTORY: Final = Path(__file__).parent / "prompts"


class PromptStep(StrEnum):
    """The steps with a prompt file. The value is the start of the file name."""

    LETTER_READING = "letter_reading"
    TRANSLATION = "translation"
    AUTHORITY_RECOGNITION = "authority_recognition"
    EXPLANATION = "explanation"
    REPLY_PREVIEW = "reply_preview"
    REPLY_CHAT_ANSWER = "reply_chat_answer"
    EXPLANATION_CHAT = "explanation_chat"
    GERMAN_LETTER = "german_letter"
    MCP_EXPLAIN_OFFICIAL_TOPIC = "mcp_explain_official_topic"


class PromptFileInvalidError(Exception):
    """A prompt file is missing or cannot be used.

    This is a mistake in the settings or in the files, so it is not temporary.
    The message names the file and never repeats its text.
    """


@dataclass(frozen=True, kw_only=True)
class PromptFile:
    """One loaded prompt file.

    Attributes:
        text: The instructions. Windows line breaks are already changed.
        prompt_version: The file name without `.md`, for example
            `explanation_v1`. `token_usages` stores exactly this value.
    """

    text: str = field(repr=False)
    prompt_version: str


def load_prompt_file(
    prompt_step: PromptStep,
    version_number: int,
    directory: Path = PROMPT_FILES_DIRECTORY,
) -> PromptFile:
    """Load one prompt file. Each file is read only once per process.

    Args:
        prompt_step: The step that needs its instructions.
        version_number: The version from the settings, from 1.
        directory: The folder of the files. Only tests use another one.

    Returns:
        The text and the prompt version.

    Raises:
        PromptFileInvalidError: The version is below 1, or the file is
            missing, empty or not UTF-8.
    """
    return _read_prompt_file(prompt_step, version_number, directory)


# The files are part of the image and never change while the app runs. An
# error is not kept, so the next call tries again.
@cache
def _read_prompt_file(
    prompt_step: PromptStep, version_number: int, directory: Path
) -> PromptFile:
    prompt_version = f"{prompt_step}_v{version_number}"
    file_name = f"{prompt_version}.md"
    if version_number < 1:
        raise PromptFileInvalidError(
            f"The prompt file {file_name} is not possible: "
            "the version must be at least 1."
        )

    # In text mode Python also turns Windows line breaks into "\n", so a
    # prompt is the same on every computer.
    try:
        text = (directory / file_name).read_text(encoding="utf-8")
    except FileNotFoundError as error:
        raise PromptFileInvalidError(
            f"The prompt file {file_name} is missing."
        ) from error
    except UnicodeDecodeError as error:
        raise PromptFileInvalidError(
            f"The prompt file {file_name} is not valid UTF-8."
        ) from error

    # A model without instructions would still answer, so stop here.
    if not text.strip():
        raise PromptFileInvalidError(f"The prompt file {file_name} is empty.")
    return PromptFile(text=text, prompt_version=prompt_version)
