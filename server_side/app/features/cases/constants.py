"""Fixed values of the `cases` feature (DATA_MODEL §3.12)."""

from enum import StrEnum


class CaseReferenceKind(StrEnum):
    """The kinds of a reference number that identify a case (PRD C-01).

    The header of a letter also knows the kind `other`. Such a number never
    makes a case and never stands in its history (MEMORY D-382).
    """

    AKTENZEICHEN = "aktenzeichen"
    KUNDENNUMMER = "kundennummer"
    BG_NUMMER = "bg_nummer"
    VERSICHERTENNUMMER = "versichertennummer"
