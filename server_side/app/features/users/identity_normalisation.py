"""Normalise names and the date of birth for the identity hash (MEMORY D-123).

At registration, the backend checks if a person already has an account
(PRD A-07). People type the same name in different ways, so we compare one
fixed "normalised" form. T-045 joins the parts with `|` and builds the
HMAC from them (SECURITY §5.4).

The rule is permanent. Once identity hashes are stored, any change here
makes old hashes stop matching (MEMORY D-123).
"""

import unicodedata
from datetime import date, datetime

# The German spellings, so "Müller" and "Mueller" give the same result.
# `casefold()` already turns "ß" into "ss"; the rule stays, so this list
# matches the decision word for word (MEMORY D-123).
GERMAN_LETTER_REPLACEMENTS = str.maketrans({"ü": "ue", "ö": "oe", "ä": "ae", "ß": "ss"})

# Hyphen-minus, hyphen (U+2010), non-breaking hyphen (U+2011) and en dash
# (U+2013). Phone keyboards often insert the last three (MEMORY D-123).
HYPHEN_CHARACTERS = "-‐‑–"

# Straight apostrophe, typographic apostrophe (U+2019) and modifier letter
# apostrophe (U+02BC).
APOSTROPHE_CHARACTERS = "'’ʼ"

# The ASCII full stop. "Md. Rahim", "Md.Rahim" and "Md Rahim" are the same
# name, so a period becomes a space, like a hyphen (MEMORY D-189).
PERIOD_CHARACTER = "."

# Every hyphen and every period becomes a space, and every apostrophe is
# removed.
CHARACTERS_REPLACED_BY_SPACE = HYPHEN_CHARACTERS + PERIOD_CHARACTER
NAME_PUNCTUATION_REPLACEMENTS = str.maketrans(
    CHARACTERS_REPLACED_BY_SPACE,
    " " * len(CHARACTERS_REPLACED_BY_SPACE),
    APOSTROPHE_CHARACTERS,
)


def normalise_name(name: str) -> str:
    """Bring a first name or last name into its fixed, comparable form.

    Example: "  MÜLLER-Lüdenscheidt " and "mueller luedenscheidt" both
    become "mueller luedenscheidt".

    Args:
        name: The name as the user typed it.

    Returns:
        The normalised name.

    Raises:
        ValueError: Nothing is left after normalisation, for example for
            "", "   ", "-", "." or "'".
    """
    # Step 1: NFC joins a "u" + combining "¨" (two characters) into one
    # "ü", so the German rule below can find it (MEMORY D-123).
    normalised_name = unicodedata.normalize("NFC", name)

    # Step 2: `casefold()` is a stronger `lower()`. It also turns the
    # capital "ẞ" into "ss".
    normalised_name = normalised_name.casefold()

    # Step 3: the German rules run before accents are removed, so "müller"
    # becomes "mueller", not "muller" (MEMORY D-123).
    normalised_name = normalised_name.translate(GERMAN_LETTER_REPLACEMENTS)

    # Step 4: NFKD splits "é" into "e" + a combining accent. Then we drop
    # every combining mark. Letters that do not split, like "ø" or "ł",
    # stay as they are.
    decomposed_name = unicodedata.normalize("NFKD", normalised_name)
    normalised_name = "".join(
        character
        for character in decomposed_name
        if not unicodedata.combining(character)
    )

    # Step 5: "Meyer-Schmidt" matches "Meyer Schmidt", "Md.Rahim" matches
    # "Md Rahim", and "D'Souza" matches "DSouza".
    normalised_name = normalised_name.translate(NAME_PUNCTUATION_REPLACEMENTS)

    # Steps 6 and 7: `split()` without an argument splits at every kind of
    # whitespace (spaces, tabs, line breaks) and drops it at both ends. So
    # joining with one space collapses and trims in one go.
    normalised_name = " ".join(normalised_name.split())

    # Two empty names would always match, so an empty result must never
    # reach the hash. We check the result, not the input, so "-" or "'"
    # are rejected too (MEMORY D-123).
    if not normalised_name:
        raise ValueError("The name is empty after normalisation.")

    return normalised_name


def normalise_date_of_birth(date_of_birth: date) -> str:
    """Write a date of birth in its fixed form, `YYYY-MM-DD` (MEMORY D-123).

    Args:
        date_of_birth: The date of birth, without a time.

    Returns:
        The date as ISO text, for example "1990-05-01".

    Raises:
        TypeError: A `datetime` was given. It would add a time to the text,
            and the same person would get a different hash.
    """
    # A `datetime` is also a `date` for Python and mypy, so only this check
    # stops it. A date of birth has no time (RULES §4.5).
    if isinstance(date_of_birth, datetime):
        raise TypeError("The date of birth must be a date, not a datetime.")

    return date_of_birth.isoformat()
