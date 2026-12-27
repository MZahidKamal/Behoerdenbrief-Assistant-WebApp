"""Compare the attachments of a German letter with the Bengali preview (RAG §8.1).

A letter that says "the papers are enclosed" without any paper harms the user:
the authority waits for them, or thinks that they were lost. The prompt forbids
it, but a prompt alone is no guarantee. So this module counts the attachments of
the preview and finds the German words that claim one.

All words stand here, in one place. Two kinds of sentences must stay possible:

- the letter repeats what the authority wants ("Sie bitten mich, den Nachweis
  beizufügen"), or speaks of a form that came with its letter,
- a document follows later ("Den Nachweis reiche ich nach").

In doubt, a claim is found: a wrong refusal costs a second try. Known limits: a
sentence that sends one document now and another one later counts as "later", and
a claim in other words, such as "Die Unterlagen finden Sie im Umschlag", is not
found.

All functions are pure. No log line and no error holds a text (SECURITY §15).
"""

import re
import unicodedata
from typing import Final


def _compile_bengali(pattern: str) -> re.Pattern[str]:
    # "য়" has two ways to be written. NFC gives one of them on both sides.
    return re.compile(unicodedata.normalize("NFC", pattern), re.MULTILINE)


# The three sections of a preview, also with bold signs or without the colon.
_SECTION_HEADING: Final = _compile_bengali(
    r"^[ \t*#_-]*(উদ্দেশ্য|বিষয়বস্তু|সংযুক্তি)(?:সমূহ|গুলো|গুলি)?[ \t*_]*(?:[:ঃ：][ \t*_]*|$)"
)
_ATTACHMENT_HEADING: Final = "সংযুক্তি"
_NONE_WORDS: Final = frozenset({"নেই", "নাই"})
# "কোনো সংযুক্তি নেই", "এখনও কিছু নেই", "আপাতত নেই"
_FIRST_WORDS_BEFORE_NONE: Final = frozenset(
    {"কোনো", "কোন", "কিছু", "কিছুই", "এখন", "এখনো", "এখনও", "আপাতত", "সংযুক্তি"}
)
_WORD_LIMITS: Final = re.compile(r"[\s.,;:।()\[\]*_\"'“”‘’–—•-]+")
# A comma inside a number separates nothing.
_BETWEEN_DOCUMENTS: Final = re.compile(r",(?![0-9০-৯])|;|\+|\s(?:এবং|ও|আর|und)\s")

# From here on, the texts are in small letters, with "ae", "oe", "ue" and "ss".
_UMLAUTS: Final = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue"})
# The dot of a date, of "z. B." or of "Nr." ends no sentence. So a word needs three
# letters, or it is one of these: "Ich sende den Nachweis später zu."
SENTENCE_END_AFTER_WORD: Final = (
    r"(?:(?<=[^\W\d_]{3}[.!?])|(?<=\b(?:ab|an|da|du|er|es|ja|so|um|wo|zu)[.!?]))\s+"
)
_SENTENCE_END: Final = re.compile(
    rf"{SENTENCE_END_AFTER_WORD}"
    r"|(?<=[0-9]{4}\.)\s+(?=[A-ZÄÖÜ])|(?<=[€%)]\.)\s+|;\s*"
)
_WORD_END: Final = r"(?=\s*(?:[,;:.!?()]|$|und\b|sowie\b))"

# Words that always mean "enclosed".
_ENCLOSED: Final = re.compile(
    r"\b(?:anbei|(?:an|bei|in)liegend\w*|anhaengend\w*"
    r"|(?:beigefueg|beigeleg|beigeheftet|angefueg|angehaeng|mitgeschickt|mitgesandt"
    r"|mitgesendet)\w*"
    r"|(?:in|als|im|siehe|mit)\s+(?:(?:der|den|dieser|meiner|einer)\s+)?"
    # "Anlage KdU" is the name of a form of the Jobcenter.
    r"(?:anlagen?|anhang)\b(?!\s+(?:kdu|eks?|hg|ki|sv|ve|we|vm|uh[0-9]?)\b))"
    r"|^\W*anlagen?\s*:"
)
# "füge ich ... bei", "liegen ... bei", "hänge ich ... an"
_ENCLOSED_IN_TWO_PARTS: Final = re.compile(
    rf"\b(?:fuege|lege|liegt|liegen)\b(?P<middle>.*?)\bbei{_WORD_END}"
    rf"|\bhaenge\b(?P<other_middle>.*?)\ban{_WORD_END}"
)
_SENT_NOW: Final = re.compile(
    r"\b(?:sende|schicke|uebersende|uebermittele?|uebermittle|ueberreiche|uebergebe"
    r"|beifuege|beilege|zusende|einreiche|zurueckschicke|zuruecksende)\b"
    rf"|\breiche\b.*?\bein{_WORD_END}|\blege\b.*?\bvor{_WORD_END}"
    r"|\b(?:hiermit|mit diesem (?:schreiben|brief))\b.*?"
    r"\b(?:erhalten sie|eingereicht|uebersandt|gesendet|gesandt|geschickt|vorgelegt"
    r"|uebermittelt)\b"
    r"|\berhalten sie\b.*?\b(?:hiermit|mit diesem (?:schreiben|brief))\b"
)
# Only a subject: "Einreichung der angeforderten Unterlagen"
_SENT_IN_SUBJECT: Final = re.compile(
    r"(?:^|[-–—:,]\s*)(?:einreichung|uebersendung|zusendung|uebermittlung|vorlage"
    r"|ruecksendung|nachreichung)\b"
)
# "Ich sende" needs a paper: "Ich sende Ihnen diese Antwort" claims nothing.
_PAPER: Final = re.compile(
    r"\w*(?:unterlage|dokument|nachweis|bescheid|formular|frageb(?:o|oe)gen"
    r"|erklaerung|kopie|vertra(?:g|eg)|auszu(?:g|eg)|bescheinigung|beleg|rechnung"
    r"|vordruck|foto|urkunde|zeugnis|ausweis|aufstellung|papiere|quittung|attest"
    r"|antragsformular)\w*"
    r"|(?:ausgefuellt|unterschrieben|unterzeichnet)\w*\s+(?:\w+\s+){0,2}\w*antrag\w*"
)
# Papers of the authority: "gegen Ihren Bescheid", "zu dem Fragebogen".
_PAPER_OF_AUTHORITY: Final = re.compile(
    r"\b(?:zu|auf|gegen|aus|nach|laut|gemaess|bezueglich|hinsichtlich|wegen|in|von"
    r"|ueber)\s+(?:ihre[mnrs]?|ihr|de[mnr]|das|die|diese[mnrs]?)\s+(?:\w+\s+)?"
    r"\w*(?:bescheid|rechnung|frageb(?:o|oe)gen|formular)\w*"
    r"|\bzu[mr]\s+\w*(?:bescheid|rechnung|fragebogen|formular)\w*"
    r"|\bfolgende[nrs]?\s+\w*erklaerung\w*"
)
_LATER: Final = re.compile(
    r"\b(?:spaeter|sobald|nachtraeglich|demnaechst|in kuerze|gesondert|separat"
    r"|getrennt|morgen|innerhalb|falls|wenn|sofern|naechste[mnrs]?)\b"
    rf"|\bnach{_WORD_END}"
    r"|\bbis (?:zum |spaetestens |ende |anfang )+[0-9. ]*"
    r"(?!\s*(?:verlangt|gefordert|erbeten|benoetigt|angefordert|genannt))\b"
)
# "dass ich ... sende": the sentence speaks about sending, it does not send.
_REPORTED: Final = re.compile(
    r"\b(?:dass|ob|wie|wann|wohin|welche[mnrs]?|bevor)\s+ich\b[^,]*$"
)
_REFUSED_BEFORE: Final = re.compile(
    r"\b(?:nicht(?:\s+\w+){0,2}|(?:kein\w*|ohne)(?:\s+(?!und\b)\w+){0,4})\s*$"
)
_REFUSED_INSIDE: Final = re.compile(r"\b(?:nicht|kein\w*)\b")

# The words about what the authority has enclosed, or wants to get. Only these
# words are cut out: the rest of the sentence can still claim an attachment.
_WANT: Final = (
    r"(?:bitten|baten|fordern|forderten|verlangen|verlangten|moechten|wuenschen)"
)
_AUTHORITY_PAPER: Final = r"(?:schreibens?|brief(?:es|s)?|bescheid(?:es|s)?|mahnung)"
_ABOUT_AUTHORITY: Final = re.compile(
    # "Sie bitten mich, den Nachweis beizufügen"
    rf"\b(?:sie\s+(?:\w+\s+)?{_WANT}|{_WANT}\s+sie)\b.*?"
    r"(?:\bzu\s+\w+en\b|\b\w+zu\w+en\b)"
    # "Sie haben ein Formular beigefügt", "das Sie beigefügt haben"
    r"|\b(?:sie\s+(?:haben|hatten)|(?:haben|hatten)\s+sie)\b[^,]*"
    r"|\bsie\s+[^,]*?\b(?:haben|hatten)\b"
    rf"|(?<!zu )\bihrem\s+(?:\w+\s+)?{_AUTHORITY_PAPER}\b[^,]*\b(?:liegt|liegen)\b[^,]*"
    rf"|\bihre[mnrs]?\s+(?:{_AUTHORITY_PAPER}\s+(?:vom\s+[0-9. ]+)?)?"
    r"(?:beigefuegte|beigelegte|beiliegende)[mnrs]?\b"
    r"|\bvon\s+ihnen\s+(?:beigefuegte|beigelegte)[mnrs]?\b"
    rf"|\b(?:anlagen?|anhang)\s+(?:zu\s+)?ihre[mrs]\s+{_AUTHORITY_PAPER}\b"
)


def count_preview_attachments(reply_preview: str) -> int:
    """Count the documents in the section of the attachments.

    A document that is written on one line with others is counted by the signs
    between them. In doubt the number is too high: a source is read generously.

    Args:
        reply_preview: The Bengali preview that was sent.

    Returns:
        The number; 0 for "নেই", for an empty section and without a section.
    """
    text = unicodedata.normalize("NFC", reply_preview)
    headings = list(_SECTION_HEADING.finditer(text))
    document_count = 0
    for position, heading in enumerate(headings):
        if heading[1] != _ATTACHMENT_HEADING:
            continue
        is_last = position + 1 == len(headings)
        section_end = len(text) if is_last else headings[position + 1].start()
        for line in text[heading.end() : section_end].splitlines():
            words = [word for word in _WORD_LIMITS.split(line) if word]
            if words and not _says_none(words):
                document_count += 1 + len(_BETWEEN_DOCUMENTS.findall(line))
    return document_count


def claims_attachment(text: str, *, is_subject: bool = False) -> bool:
    """Find out whether a German text says that a paper comes with the letter.

    Args:
        text: The subject or one paragraph, without invisible signs.
        is_subject: Whether the text is the subject. There, "Einreichung der
            Unterlagen" is a claim too.

    Returns:
        Whether one of its sentences claims it.
    """
    return any(
        _sentence_claims_attachment(_prepare_sentence(sentence), is_subject=is_subject)
        for sentence in _SENTENCE_END.split(unicodedata.normalize("NFC", text))
        if sentence
    )


def _says_none(words: list[str]) -> bool:
    return words[0] in _NONE_WORDS or (
        words[-1] in _NONE_WORDS and words[0] in _FIRST_WORDS_BEFORE_NONE
    )


def _prepare_sentence(sentence: str) -> str:
    text = sentence.casefold().translate(_UMLAUTS).strip()
    return _ABOUT_AUTHORITY.sub(" ", text)


def _sentence_claims_attachment(sentence: str, *, is_subject: bool) -> bool:
    return (
        _says_enclosed(sentence)
        or _says_sent_now(sentence)
        or (
            is_subject
            and _SENT_IN_SUBJECT.search(sentence) is not None
            and _names_own_paper(sentence)
        )
    )


def _says_enclosed(sentence: str) -> bool:
    return any(
        not _REFUSED_BEFORE.search(sentence[: match.start()])
        for match in _ENCLOSED.finditer(sentence)
    ) or any(
        not _REFUSED_INSIDE.search(match["middle"] or match["other_middle"] or "")
        for match in _ENCLOSED_IN_TWO_PARTS.finditer(sentence)
    )


def _says_sent_now(sentence: str) -> bool:
    if _LATER.search(sentence) or not _names_own_paper(sentence):
        return False
    return any(
        not _REPORTED.search(sentence[: match.start()])
        and not _REFUSED_INSIDE.search(sentence[match.start() :])
        and not _REFUSED_BEFORE.search(sentence[: match.start()])
        for match in _SENT_NOW.finditer(sentence)
    )


def _names_own_paper(sentence: str) -> bool:
    return _PAPER.search(_PAPER_OF_AUTHORITY.sub(" ", sentence)) is not None
