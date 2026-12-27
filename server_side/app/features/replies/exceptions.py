"""Errors of the `replies` feature.

They stop the rendering of a letter. No error holds a text of the letter or a
value of the user (SECURITY §15).
"""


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
