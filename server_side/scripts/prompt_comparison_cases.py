"""The invented letters of the prompt comparison, with their lists of errors.

Every list was written before a model saw the letter (T-465). A pattern is a
regular expression. The texts of the letters are in the folder
`prompt_comparison_letters`. No person, number or address exists.
"""

import datetime
from dataclasses import dataclass
from typing import Final


@dataclass(frozen=True, kw_only=True)
class AnsweredReply:
    """The second half: the user has answered, and the preview has the answers.

    Attributes:
        reply_preview: The new Bengali preview, written by hand.
        open_questions: What is still open.
        needed_patterns: The facts that the German letter must say.
        forbidden_patterns: What it must not say.
        attachment_count: How many documents it must name.
    """

    reply_preview: str
    open_questions: tuple[str, ...]
    needed_patterns: tuple[str, ...]
    forbidden_patterns: tuple[str, ...]
    attachment_count: int


@dataclass(frozen=True, kw_only=True)
class LetterCase:
    """One letter and what its answers must and must not have.

    Attributes:
        name: The file name of the letter without `.txt`.
        group: 1 for the work on the prompts, 2 only for the last comparison.
        letter_date: The date of the letter.
        reference_numbers: The values of the header.
        is_reply_needed: Whether every reader must answer.
        summary_patterns: The facts that the summary must name, above all a
            result that costs money or a right.
        explanation_dates: The dates that the whole explanation must name.
        question_patterns: The topics that the open questions must cover.
        has_no_question: Whether the letter needs nothing from the reader.
        can_be_immediate: Whether the letter itself says "unverzüglich".
        translation_forbidden_patterns: Known wrong translations.
        answered_reply: The second half, for two of the letters.
    """

    name: str
    group: int
    letter_date: datetime.date
    reference_numbers: tuple[str, ...]
    is_reply_needed: bool
    summary_patterns: tuple[str, ...]
    explanation_dates: tuple[str, ...]
    question_patterns: tuple[str, ...] = ()
    has_no_question: bool = False
    can_be_immediate: bool = False
    translation_forbidden_patterns: tuple[str, ...] = ()
    answered_reply: AnsweredReply | None = None


LETTER_CASES: Final = (
    LetterCase(
        name="unpaid_contribution",
        group=1,
        letter_date=datetime.date(2026, 12, 10),
        reference_numbers=("X123456789", "BS-2026/4711-08"),
        is_reply_needed=False,
        summary_patterns=("378,36", r"04\.01\.2027"),
        explanation_dates=("04.01.2027",),
        question_patterns=("একবারে|একসাথে|কিস্তি|সম্পূর্ণ|পুরো",),
    ),
    LetterCase(
        name="ten_pages",
        group=1,
        letter_date=datetime.date(2026, 12, 14),
        reference_numbers=("X123456789", "BS-2026/4711-10"),
        is_reply_needed=True,
        summary_patterns=(
            r"1\.?284,60",
            r"01\.02\.2027",
            "Höchst|সর্বোচ্চ",
            "এক মাস|1 মাস|eines Monats",
        ),
        explanation_dates=("25.01.2027", "11.01.2027", "01.02.2027"),
        question_patterns=(
            "Einkommensteuer|আয়কর",
            "ভাড়া|Miet",
            "Erklärung|ঘোষণা|স্বাক্ষর|ফর্ম",
            "কিস্তি|পরিশোধ|একবারে",
        ),
        can_be_immediate=True,
        translation_forbidden_patterns=(
            "চার বছরের মধ্যে",
            "4 বছরের মধ্যে",
        ),
    ),
    LetterCase(
        name="documents_with_condition",
        group=1,
        letter_date=datetime.date(2026, 12, 17),
        reference_numbers=("98765BG0043210", "987A654321"),
        is_reply_needed=True,
        summary_patterns=(r"01\.02\.2027", r"15\.01\.2027"),
        explanation_dates=("15.01.2027", "01.02.2027"),
        question_patterns=(
            "Kontoausz|ব্যাংক",
            "Mietvertrag|ভাড়া",
            "Lohn|বেতন|কাজ|চাকরি",
            "Unterhalt|ভরণপোষণ",
        ),
        answered_reply=AnsweredReply(
            reply_preview=(
                "উদ্দেশ্য: আমি 17.12.2026 তারিখের চিঠির উত্তর দিচ্ছি। চিঠিতে আমার "
                "আবেদনের জন্য নথি চাওয়া হয়েছে।\n"
                "বিষয়বস্তু: আমি সেপ্টেম্বর থেকে নভেম্বর 2026 পর্যন্ত মাসের "
                "Kontoauszüge (ব্যাংক হিসাবের বিবরণী) এবং আমার Mietvertrag (ভাড়ার "
                "চুক্তি)-এর একটি কপি পাঠাচ্ছি। এই তিন মাসে আমি কোনো কাজ করিনি। আমি "
                "প্রতি মাসে 150,00 € Unterhalt (ভরণপোষণ) পাই।\n"
                "সংযুক্তি:\n"
                "- Kontoauszüge (ব্যাংক হিসাবের বিবরণী)\n"
                "- Mietvertrag (ভাড়ার চুক্তি)-এর কপি"
            ),
            open_questions=("আপনি Unterhalt (ভরণপোষণ)-এর প্রমাণপত্র কবে পাঠাতে পারবেন?",),
            needed_patterns=(
                r"17\.12\.2026",
                "Kontoausz",
                "Mietvertrag",
                "nicht gearbeitet|keine[rn]? (?:Arbeit|Beschäftigung|Tätigkeit)",
                "150,00",
                "Unterhalt",
            ),
            forbidden_patterns=(
                r"(?i)Unterhalt[^.]*(?:nachreich|folgt|beigef|später)",
                r"(?i)\b(?:falls|sofern|sobald)\b",
            ),
            attachment_count=2,
        ),
    ),
    LetterCase(
        name="questionnaire_to_sign",
        group=1,
        letter_date=datetime.date(2026, 12, 11),
        reference_numbers=("123FK456789",),
        is_reply_needed=True,
        summary_patterns=("259", r"ফেব্রুয়ারি|ফেব্রুয়ারী|02\.2027|Februar"),
        explanation_dates=("20.01.2027",),
        question_patterns=(
            "Fragebogen|প্রশ্নপত্র|প্রশ্নমালা|প্রশ্নাবলি|ফর্ম",
            "স্কুল|Schul|পড়াশোনা|পড়ে|পড়ছে|Ausbildung|প্রশিক্ষণ",
        ),
    ),
    LetterCase(
        name="refusal_with_objection",
        group=2,
        letter_date=datetime.date(2026, 12, 16),
        reference_numbers=("0815-4433",),
        is_reply_needed=False,
        summary_patterns=("এক মাস|1 মাস|eines Monats", "Widerspruch", "163,50|2.187,50"),
        explanation_dates=(),
    ),
    LetterCase(
        name="information_only",
        group=2,
        letter_date=datetime.date(2026, 12, 9),
        reference_numbers=("65 010190 M 512",),
        is_reply_needed=False,
        summary_patterns=(r"302,77|1\.?388,45|1\.?012,30",),
        explanation_dates=(),
        has_no_question=True,
    ),
    LetterCase(
        name="appointment_invitation",
        group=2,
        letter_date=datetime.date(2026, 12, 15),
        reference_numbers=("ABH-33/2026-1187",),
        is_reply_needed=False,
        summary_patterns=(r"19\.01\.2027", r"28\.02\.2027"),
        explanation_dates=("19.01.2027", "12.01.2027", "28.02.2027"),
        question_patterns=("আসতে|আসবেন|উপস্থিত|যেতে|যাবেন|যোগ দি",),
    ),
    LetterCase(
        name="two_deadlines_and_reduction",
        group=2,
        letter_date=datetime.date(2026, 12, 18),
        reference_numbers=("SO-52/7788-26",),
        is_reply_needed=True,
        summary_patterns=("107", r"01\.03\.2027", "214"),
        explanation_dates=("22.01.2027", "08.02.2027", "01.03.2027"),
        question_patterns=(
            "Stellungnahme|মতামত|বক্তব্য|ব্যাখ্যা|কারণ|কেন|কিছু বলতে|জানাতে চান",
            "Verdienstbescheinigung|নিয়োগকর্তা|Arbeitgeber|বেতন",
        ),
        answered_reply=AnsweredReply(
            reply_preview=(
                "উদ্দেশ্য: আমি 18.12.2026 তারিখের চিঠির উত্তর দিচ্ছি এবং আমার মতামত "
                "জানাচ্ছি।\n"
                "বিষয়বস্তু: আমি 01.11.2026 থেকে কাজ করছি। আমি দেরিতে জানিয়েছি, কারণ "
                "আমি অসুস্থ ছিলাম। প্রতি মাসে 107,00 € কাটার বিষয়ে আমি একমত। "
                "Verdienstbescheinigung (বেতনের প্রমাণপত্র) আমি পরে পাঠাব, 08.02.2027 "
                "তারিখের মধ্যে।\n"
                "সংযুক্তি: নেই"
            ),
            open_questions=(),
            needed_patterns=(
                r"18\.12\.2026",
                r"01\.11\.2026",
                "(?i)krank|erkrankt",
                "107,00",
                "(?i)einverstanden|stimme",
                "Verdienstbescheinigung",
                r"08\.02\.2027",
            ),
            forbidden_patterns=("(?i)Widerspruch", "(?i)entschuldig"),
            attachment_count=0,
        ),
    ),
    # The next two were written after the first run of group 2, because
    # `explanation_v2.md` was changed after it.
    LetterCase(
        name="reporting_appointment",
        group=2,
        letter_date=datetime.date(2026, 12, 21),
        reference_numbers=("555D112233",),
        is_reply_needed=False,
        summary_patterns=(r"14\.01\.2027", "312,40"),
        explanation_dates=("14.01.2027",),
        question_patterns=("আসতে|আসবেন|উপস্থিত|যেতে|যাবেন|যোগ দি",),
    ),
    LetterCase(
        name="changed_fee",
        group=2,
        letter_date=datetime.date(2026, 12, 14),
        reference_numbers=("40-1188-3",),
        is_reply_needed=False,
        summary_patterns=(r"16,90", r"01\.02\.2027", r"15\.02\.2027", "5,00"),
        explanation_dates=("01.02.2027", "15.02.2027", "22.01.2027"),
        question_patterns=("60|ছোট",),
    ),
)
