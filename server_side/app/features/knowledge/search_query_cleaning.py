"""Removes long numbers from search queries (RAG §6.1 step 1, MEMORY D-220).

A language model writes the queries from the text of a letter. The prompt
tells it to leave out everything about the person. This code is the second
line of defence, before a query goes to a search or an outside service.
"""

import re
import unicodedata
from collections.abc import Sequence
from typing import Final

# Between two digits of one number may be one space, or one mark with or
# without a space around it: "030 1234567", "12.03.2026", "1. 3. 1985". The
# marks are dot, slash, hyphen and the signs that look like these two.
_SEPARATOR: Final = r"(?: ?[./\u2044\u2215\-\u2010-\u2015\u2212] ?| )"

# More than 4 digits, with the letters that touch them. `\d` matches the
# digits of every script. 4 digits stay, because a year has 4.
_LONG_NUMBER: Final = re.compile(rf"(?<!\w)\w*?\d(?:{_SEPARATOR}?\d){{4,}}\w*")

# One word with more than 4 digits that are not together, for example the
# number of an identity card.
_WORD_WITH_MANY_DIGITS: Final = re.compile(r"(?<!\w)(?:[^\W\d]*\d){5,}\w*")


def clean_search_queries(search_queries: Sequence[str]) -> list[str]:
    """Remove long numbers from search queries and drop useless queries.

    Dates, phone numbers, IBANs and customer numbers have more than 4 digits.
    Short numbers stay, because the search needs them: "§ 28", "SGB 5",
    "2026".

    It cannot find names or addresses. Only the prompt rule keeps these out
    (RAG §6.1). It writes no log line, because a query can hold personal data.

    Args:
        search_queries: The queries of the language model.

    Returns:
        The cleaned queries in the same order. A query without any letter and
        a repeated query are left out, so the list can be empty.
    """
    cleaned_queries = [_clean_search_query(query) for query in search_queries]
    return list(
        dict.fromkeys(
            query
            for query in cleaned_queries
            if any(character.isalpha() for character in query)
        )
    )


def _clean_search_query(search_query: str) -> str:
    # Control characters and halves of a character ("surrogates") become spaces.
    # The database refuses some of them, and the error text of its driver would
    # then show the whole query.
    query = "".join(
        " " if unicodedata.category(character) in {"Cc", "Cs"} else character
        for character in search_query
    )
    # NFKC comes before the numbers: it turns full-width digits, digits in
    # circles and special spaces into the usual ones.
    query = _tidy_spaces(unicodedata.normalize("NFKC", query))
    query = _LONG_NUMBER.sub(" ", query)
    query = _WORD_WITH_MANY_DIGITS.sub(" ", query)
    return _tidy_spaces(query)


def _tidy_spaces(text: str) -> str:
    return " ".join(text.split())
