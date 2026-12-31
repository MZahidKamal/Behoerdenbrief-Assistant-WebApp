"""What a reply takes from the current header of its letter (PRD R-03, RAG §7.6).

The template and the check of the German letter both need the header. They get it
from one object that is read once, so they never use two versions.
"""

from typing import Final
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.encryption import EncryptionKeys
from app.core.hidden_values_model import HiddenValuesModel
from app.features.letters.current_header_service import find_confirmed_header
from app.features.replies.exceptions import (
    HeaderNotConfirmedError,
    RecipientAddressMissingError,
)

_LETTER_DATE_FORMAT: Final = "Ihr Schreiben vom %d.%m.%Y"


class ReplyHeader(HiddenValuesModel):
    """The parts of a reply that come from one confirmed header version.

    The texts are exactly as the user confirmed them. Nothing is escaped for
    HTML: the template must do that.

    Attributes:
        header_version_id: The header version that everything here is from.
        recipient_address: The address of the authority. It can have several lines.
        reference_lines: One line "label: value" per number, in the order of the
            header.
        letter_date_line: "Ihr Schreiben vom DD.MM.YYYY". `None` without a letter
            date, and always for a letter that the user writes from a case.
        reference_numbers: Only the values, for the check of the German letter.
            Its body must not have one of them.
    """

    header_version_id: UUID
    recipient_address: str
    reference_lines: tuple[str, ...]
    letter_date_line: str | None
    reference_numbers: tuple[str, ...]


async def read_reply_header(
    database_session: AsyncSession,
    *,
    user_id: UUID,
    letter_id: UUID,
    encryption_keys: EncryptionKeys,
) -> ReplyHeader:
    """Read everything that a reply needs from the current confirmed header.

    Call it before the model, because a refusal must cost nothing. The caller has
    already checked that the user owns the letter (`lock_ready_letter`). Read the
    header only once per reply, and use this one object for the check of the
    German letter and for the template.

    Nothing is escaped for HTML here.

    Args:
        database_session: The session of the caller.
        user_id: The user who must own the letter.
        letter_id: The letter.
        encryption_keys: The keys for the header.

    Returns:
        The parts of the reply.

    Raises:
        HeaderNotConfirmedError: The user has not confirmed the header.
        RecipientAddressMissingError: The header has no address of the sender.
        DecryptionFailedError: The header cannot be read.
    """
    confirmed_header = await find_confirmed_header(
        database_session,
        user_id=user_id,
        letter_id=letter_id,
        encryption_keys=encryption_keys,
    )
    if confirmed_header is None:
        raise HeaderNotConfirmedError
    header = confirmed_header.header
    # The authority that sent the letter gets the reply.
    recipient_address = (header.sender.address or "").strip()
    if not recipient_address:
        raise RecipientAddressMissingError

    # A letter from a case answers no letter, also when its user has written a
    # date into the header (RAG §7.6).
    letter_date = header.letter_date if confirmed_header.is_uploaded else None
    return ReplyHeader(
        header_version_id=confirmed_header.header_version_id,
        recipient_address=recipient_address,
        reference_lines=tuple(
            # Some labels already end with the colon that is printed in the letter.
            f"{number.label.rstrip(' :')}: {number.value}"
            for number in header.reference_numbers
        ),
        letter_date_line=(
            letter_date.strftime(_LETTER_DATE_FORMAT) if letter_date else None
        ),
        reference_numbers=tuple(number.value for number in header.reference_numbers),
    )
