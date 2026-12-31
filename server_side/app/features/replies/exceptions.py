"""Errors of the `replies` feature (API_DESIGN §3.3, §4.6).

No error holds a text of the letter or of the chat, or a value of the user
(SECURITY §15).
"""

from app.core.exceptions import AppException, CommonErrorCode
from app.features.replies.constants import RepliesErrorCode


class InvalidReplyStateError(AppException):
    """The action does not fit the state of the reply or of a chat.

    Args:
        reason: A fixed sentence of our own code. The answer shows it.
    """

    code = CommonErrorCode.INVALID_STATE
    status = 409
    title = "Invalid state"

    def __init__(self, reason: str) -> None:
        super().__init__(reason)


class ChatMessageLimitReachedError(AppException):
    """The letter has all questions that the plan allows (PRD R-12)."""

    code = RepliesErrorCode.CHAT_MESSAGE_LIMIT_REACHED
    status = 403
    title = "Chat message limit reached"


class LetterUsageLimitReachedError(AppException):
    """The AI work of this letter has reached its limit (MEMORY D-346).

    It closes the chats. A new try of a failed preview is refused only when the
    calls of the preview alone have reached it (MEMORY D-349). No number is in
    the answer.
    """

    code = RepliesErrorCode.LETTER_USAGE_LIMIT_REACHED
    status = 403
    title = "Letter usage limit reached"


class HeaderNotConfirmedError(AppException):
    """The user has not confirmed the header of the letter yet (PRD R-03)."""

    code = RepliesErrorCode.HEADER_NOT_CONFIRMED
    status = 422
    title = "Letter header not confirmed"


class RecipientAddressMissingError(AppException):
    """The header has no address of the authority, so no letter can be sent there.

    The user adds it in the header of the letter (API_DESIGN §4.5).
    """

    code = RepliesErrorCode.RECIPIENT_ADDRESS_MISSING
    status = 422
    title = "Recipient address missing"


class ChatMessageNotFoundError(AppException):
    """This letter has no such message in this chat (API_DESIGN §2.3)."""

    code = CommonErrorCode.NOT_FOUND
    status = 404
    title = "Chat message not found"


class LetterNotUsableForChatError(Exception):
    """An answer of the letter chat waits for a letter without text or explanation.

    The start of the work never allows that, so it is an error of our own data.
    """

    def __init__(self) -> None:
        """Set a text without any value."""
        super().__init__("The letter of the letter chat is not complete.")


class LetterNotUsableForPreviewError(Exception):
    """A preview waits for a letter that is not ready or lacks its explanation.

    The start of the work never allows that, so it is an error of our own data.
    """

    def __init__(self) -> None:
        """Set a text without any value."""
        super().__init__("The letter of the preview is not complete.")


class LetterPlaceholderWrongError(Exception):
    """A text of the checked letter has a brace that is no allowed placeholder."""

    def __init__(self) -> None:
        """Set a text without any value."""
        super().__init__("A text of the letter has a wrong placeholder.")


class LetterSenderDataMissingError(Exception):
    """The account lacks a value that every letter needs (SECURITY §9.1)."""

    def __init__(self) -> None:
        """Set a text without any value."""
        super().__init__("The sender data of the letter is not complete.")
