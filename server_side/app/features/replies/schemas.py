"""Schemas of the `replies` feature: the answers of the model and their results.

First come the checked results, then the forms that the model must write
(RAG §7.5). `repr` shows no value of them (SECURITY §15).
"""

from typing import Annotated
from uuid import UUID

from pydantic import Field, WithJsonSchema

from app.core.hidden_values_model import HiddenValuesModel
from app.features.replies.constants import ChatAnswerBasis, GermanLetterPlaceholder
from app.integrations.llm.answers import LlmAnswer


class ReplyPreviewResult(HiddenValuesModel):
    """The checked Bengali preview of a reply.

    Attributes:
        preview_text: What the reply will say, with its line breaks.
        open_questions: What only the user knows, at most 10 questions.
    """

    preview_text: str
    open_questions: tuple[str, ...]


class ReplyChatAnswerResult(HiddenValuesModel):
    """The checked answer of a chat. Both chats of a letter use it.

    Attributes:
        answer_text: The answer in Bengali.
        answer_basis: What the answer is based on.
        used_knowledge_ids: The chunks behind the answer. Filled exactly when
            the basis is `official_sources` or `both`.
    """

    answer_text: str
    answer_basis: ChatAnswerBasis
    used_knowledge_ids: tuple[UUID, ...]


class GermanLetterResult(HiddenValuesModel):
    """The checked German letter without the parts of the template (RAG §7.6).

    Attributes:
        subject: The subject on one line.
        body_paragraphs: The paragraphs, each on one line.
        attachments: The names of the attachments; empty when there are none.
        used_placeholders: The placeholders that stand in these texts. Our code
            finds them; the model does not name them.
    """

    subject: str
    body_paragraphs: tuple[str, ...]
    attachments: tuple[str, ...]
    used_placeholders: tuple[GermanLetterPlaceholder, ...]


class LetterSenderTexts(HiddenValuesModel):
    """The texts about the sender, each on one line (SECURITY §9.1).

    The template prints them, and the same texts replace the placeholders, so
    the two can never differ. They are not escaped for HTML.

    Attributes:
        full_name: The first name, one space and the last name.
        street_line: The street and the number.
        city_line: The postal code, one space and the city.
        address: Both lines of the address on one line, with a comma.
        city_and_date: The place and the date, such as "Berlin, 03.12.2026".
    """

    full_name: str
    street_line: str
    city_line: str
    address: str
    city_and_date: str


class FilledGermanLetter(HiddenValuesModel):
    """The German letter with the data of the sender, ready for the template.

    Attributes:
        sender: The texts of the sender block, of the line with the place and the
            date, and of the name under the closing.
        subject: The subject on one line.
        body_paragraphs: The paragraphs, each on one line; never empty.
        attachments: The names of the attachments; empty when there are none.
    """

    sender: LetterSenderTexts
    subject: str
    body_paragraphs: tuple[str, ...]
    attachments: tuple[str, ...]


# The classes below are the form that the model must write. Their docstrings
# and descriptions go to the model inside the JSON schema. A field without a
# default value must be there: a forgotten list does not mean "none".


class ReplyPreviewAnswer(LlmAnswer):
    """The Bengali preview of one reply."""

    preview_text: str = Field(
        description="The complete preview in Bengali with its three sections."
    )
    open_questions: list[str] = Field(
        description="Short Bengali questions about what only the user knows; empty "
        "when nothing is missing."
    )


class ReplyChatAnswer(LlmAnswer):
    """One answer in the chat about a letter."""

    answer_text: str = Field(description="The answer in simple Bengali.")
    answer_basis: Annotated[
        str,
        WithJsonSchema(
            {"type": "string", "enum": [basis.value for basis in ChatAnswerBasis]}
        ),
    ] = Field(description="What the answer is based on.")
    used_knowledge_ids: list[str] = Field(
        default_factory=list,
        description="The ids of the knowledge blocks and search results that you "
        "used; empty when none.",
    )


class GermanLetterAnswer(LlmAnswer):
    """The subject and the body of one German letter."""

    subject: str = Field(description="The German subject on one line.")
    body_paragraphs: list[str] = Field(
        description="The German paragraphs in their order, without salutation and "
        "closing."
    )
    attachments: list[str] = Field(
        description="The German names of the attachments; empty when none."
    )
