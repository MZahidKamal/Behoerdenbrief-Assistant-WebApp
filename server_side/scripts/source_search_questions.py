"""The invented questions of `try_source_search.py`, with their right sources (T-193).

They were written before any real vector existed, and nothing here changes after the
first paid call: a wrong expectation is reported, and its result still counts.

The questions come from the topics, not from sentences of the texts. They hold no
personal data.

The right sources were compared with our 21 texts and with the 63 law pages on
1 January 2027, before the first paid call. A source is right only when it answers the
question as it is asked, without a condition that the question does not name. A short
query names several things: there, a source is right when it answers a main part.
"""

from dataclasses import dataclass
from enum import StrEnum
from typing import Final

HEALTH_INSURANCE: Final = "techniker-krankenkasse"
JOBCENTER: Final = "jobcenter"
EMPLOYMENT_AGENCY: Final = "agentur-fuer-arbeit"
HOUSING_BENEFIT: Final = "wohngeldstelle"
HOUSING_OFFICE: Final = "wohnungsamt"
FAMILY_BENEFITS: Final = "familienkasse"

# Our text about Kindergeld, and the law whose exclusion may no longer be applied.
FIRST_MONTHS_TEXT: Final = "source:familienkasse:text-kindergeld-beantragen"
FIRST_MONTHS_LAW: Final = "source:familienkasse:estg-62"


class QuestionForm(StrEnum):
    """How a question is written, or why it is in the list."""

    EVERYDAY = "everyday"
    # As the letter reading writes it (RAG §6.1).
    LETTER_QUERY = "letter_query"
    # Another word than the text has, or a compound word.
    OTHER_WORDS = "other_words"
    LAW_ONLY = "law_only"
    # An MCP client can ask in its own language.
    OTHER_LANGUAGE = "other_language"
    # Kindergeld in the first three months, with a rule of its own.
    FIRST_MONTHS = "first_months"
    WITHOUT_ANSWER = "without_answer"


@dataclass(frozen=True, kw_only=True)
class SearchQuestion:
    """One question to one authority.

    Attributes:
        authority: The name in the seed key of the authority.
        form: How the question is written.
        text: The question.
        right_sources: The seed keys of every source with the answer. Empty when the
            sources of this authority have none.
        nearest_source: Only for a question without an answer: the seed key of the
            source that comes nearest to it, but does not answer it.
    """

    authority: str
    form: QuestionForm
    text: str
    right_sources: frozenset[str]
    nearest_source: str | None = None

    @property
    def authority_key(self) -> str:
        """The seed key of the authority."""
        return f"authority:{self.authority}"


def _ask(
    authority: str, form: QuestionForm, text: str, *source_names: str
) -> SearchQuestion:
    return SearchQuestion(
        authority=authority,
        form=form,
        text=text,
        right_sources=frozenset(f"source:{authority}:{name}" for name in source_names),
    )


def _ask_without_answer(
    authority: str, text: str, *, nearest_source: str
) -> SearchQuestion:
    return SearchQuestion(
        authority=authority,
        form=QuestionForm.WITHOUT_ANSWER,
        text=text,
        right_sources=frozenset(),
        nearest_source=f"source:{authority}:{nearest_source}",
    )


_EVERYDAY = QuestionForm.EVERYDAY
_LETTER_QUERY = QuestionForm.LETTER_QUERY
_OTHER_WORDS = QuestionForm.OTHER_WORDS
_LAW_ONLY = QuestionForm.LAW_ONLY
_OTHER_LANGUAGE = QuestionForm.OTHER_LANGUAGE
_FIRST_MONTHS = QuestionForm.FIRST_MONTHS

HEALTH_INSURANCE_QUESTIONS: Final = (
    _ask(
        HEALTH_INSURANCE,
        _EVERYDAY,
        "Die Krankenkasse will einen Fragebogen von mir. Muss ich ihn ausfüllen?",
        "text-auskunft-und-nachweise",
        "sgb-5-206",
        "sgb-1-60",
    ),
    _ask(
        HEALTH_INSURANCE,
        _LETTER_QUERY,
        "Mitwirkungspflicht Krankenkasse fehlende Unterlagen",
        "text-auskunft-und-nachweise",
        "sgb-5-206",
        "sgb-1-60",
        "sgb-1-66",
    ),
    _ask(
        HEALTH_INSURANCE,
        _OTHER_WORDS,
        "Was droht mir, wenn ich der Kasse die angeforderten Papiere nicht schicke?",
        "text-auskunft-und-nachweise",
        "sgb-5-206",
        "sgb-1-66",
    ),
    _ask(
        HEALTH_INSURANCE,
        _EVERYDAY,
        "Ich bin schon lange krank. Wie lange zahlt mir die Kasse Geld?",
        "text-krankengeld",
        "sgb-5-48",
    ),
    _ask(
        HEALTH_INSURANCE,
        _LETTER_QUERY,
        "Krankengeld Arbeitsunfähigkeit Meldefrist",
        "text-krankengeld",
        "sgb-5-49",
    ),
    _ask(
        HEALTH_INSURANCE,
        _OTHER_WORDS,
        "Mein Folgeattest kam ein paar Tage zu spät. Verliere ich jetzt das Geld?",
        "text-krankengeld",
        "sgb-5-46",
        "sgb-5-49",
    ),
    _ask(
        HEALTH_INSURANCE,
        _EVERYDAY,
        "Ist meine Frau kostenlos mitversichert, wenn sie nicht arbeitet?",
        "text-freiwillige-versicherung-und-familie",
        "sgb-5-10",
    ),
    _ask(
        HEALTH_INSURANCE,
        _LETTER_QUERY,
        "freiwillige Versicherung Beitragseinstufung Einkommensnachweis",
        "text-freiwillige-versicherung-und-familie",
        "sgb-5-240",
    ),
    _ask(
        HEALTH_INSURANCE,
        _OTHER_WORDS,
        "Bis zu welchem Geburtstag läuft mein Sohn bei mir in der Kasse mit?",
        "text-freiwillige-versicherung-und-familie",
        "sgb-5-10",
    ),
    _ask(
        HEALTH_INSURANCE,
        _EVERYDAY,
        "Die Krankenkasse hat falsch entschieden. Was kann ich tun?",
        "text-widerspruch",
        "sgg-84",
    ),
    _ask(
        HEALTH_INSURANCE,
        _LETTER_QUERY,
        "Widerspruchsfrist Bescheid Krankenkasse",
        "text-widerspruch",
        "sgg-84",
    ),
    _ask(
        HEALTH_INSURANCE,
        _OTHER_WORDS,
        "Ab wann muss ich in der Apotheke nichts mehr dazuzahlen?",
        "text-widerspruch",
        "sgb-5-62",
    ),
    _ask(
        HEALTH_INSURANCE,
        _LAW_ONLY,
        "Bekomme ich Krankengeld, während ich in Elternzeit bin?",
        "sgb-5-49",
    ),
    _ask(
        HEALTH_INSURANCE,
        _OTHER_LANGUAGE,
        "For how many weeks does the health insurance pay sick pay?",
        "text-krankengeld",
        "sgb-5-48",
    ),
    # Names how much a person pays at most, but not which treatments are paid.
    _ask_without_answer(
        HEALTH_INSURANCE,
        "Zahlt die Krankenkasse eine professionelle Zahnreinigung?",
        nearest_source="sgb-5-62",
    ),
    # Says what a person must report, but nothing about the card.
    _ask_without_answer(
        HEALTH_INSURANCE,
        "Wie bekomme ich eine neue Gesundheitskarte, wenn ich sie verloren habe?",
        nearest_source="sgb-5-206",
    ),
)

JOBCENTER_QUESTIONS: Final = (
    _ask(
        JOBCENTER,
        _EVERYDAY,
        "Ich war krank und konnte nicht zum Jobcenter gehen. Was passiert jetzt?",
        "text-termine",
        "sgb-2-32",
    ),
    _ask(
        JOBCENTER,
        _LETTER_QUERY,
        "Meldeversäumnis Einladung Minderung Regelbedarf",
        "text-termine",
        "sgb-2-32",
        "sgb-2-31a",
    ),
    _ask(
        JOBCENTER,
        _OTHER_WORDS,
        "Wie viel Geld wird gestrichen, wenn ich öfter nicht zum Gespräch komme?",
        "text-termine",
        "sgb-2-32",
        "sgb-2-31a",
    ),
    _ask(
        JOBCENTER,
        _EVERYDAY,
        "Ich habe eine Arbeit abgelehnt. Bekomme ich jetzt weniger Geld?",
        "text-kuerzung-bei-pflichtverletzung",
        "sgb-2-31a",
    ),
    _ask(
        JOBCENTER,
        _LETTER_QUERY,
        "Pflichtverletzung Leistungsminderung Dauer Beginn",
        "text-kuerzung-bei-pflichtverletzung",
        "sgb-2-31b",
    ),
    _ask(
        JOBCENTER,
        _OTHER_WORDS,
        "Kann mir die Stütze ganz wegfallen, wenn ich ein Stellenangebot ausschlage?",
        "text-kuerzung-bei-pflichtverletzung",
        "sgb-2-31a",
    ),
    _ask(
        JOBCENTER,
        _EVERYDAY,
        "Das Jobcenter will meine Kontoauszüge. Was ist, wenn ich sie nicht abgebe?",
        "text-unterlagen-und-vorlaeufiger-bescheid",
        "sgb-1-66",
    ),
    _ask(
        JOBCENTER,
        _LETTER_QUERY,
        "vorläufige Entscheidung abschließende Festsetzung Einkommen",
        "text-unterlagen-und-vorlaeufiger-bescheid",
        "sgb-2-41a",
    ),
    _ask(
        JOBCENTER,
        _OTHER_WORDS,
        "Ab welchem Tag zählt mein Antrag auf Bürgergeld?",
        "text-unterlagen-und-vorlaeufiger-bescheid",
        "sgb-2-37",
    ),
    _ask(
        JOBCENTER,
        _EVERYDAY,
        "Ich soll dem Jobcenter Geld zurückgeben. Ist das richtig so?",
        "text-rueckzahlung-und-widerspruch",
        "sgb-10-50",
    ),
    _ask(
        JOBCENTER,
        _LETTER_QUERY,
        "Erstattungsbescheid Widerspruch aufschiebende Wirkung",
        "text-rueckzahlung-und-widerspruch",
        "sgb-2-39",
    ),
    _ask(
        JOBCENTER,
        _OTHER_WORDS,
        "Muss ich sofort zahlen, obwohl ich mich gegen den Bescheid wehre?",
        "text-rueckzahlung-und-widerspruch",
        "sgb-2-39",
    ),
    _ask(
        JOBCENTER,
        _LAW_ONLY,
        "Übernimmt das Jobcenter die Kaution für eine neue Wohnung?",
        "sgb-2-22",
    ),
    _ask(
        JOBCENTER,
        _LAW_ONLY,
        "Hilft mir das Jobcenter bei Mietschulden?",
        "sgb-2-22",
    ),
    _ask(
        JOBCENTER,
        _OTHER_LANGUAGE,
        "জবসেন্টারের অ্যাপয়েন্টমেন্টে না গেলে কী হয়?",
        "text-termine",
        "sgb-2-32",
    ),
    # Names the measures for work that a person must accept, but no costs that are paid.
    _ask_without_answer(
        JOBCENTER,
        "Bezahlt mir das Jobcenter den Führerschein?",
        nearest_source="sgb-2-31",
    ),
    # Says that savings come before a loan for rent debts, but names no amount.
    _ask_without_answer(
        JOBCENTER,
        "Wie viel Vermögen darf ich behalten, wenn ich Bürgergeld bekomme?",
        nearest_source="sgb-2-22",
    ),
)

EMPLOYMENT_AGENCY_QUESTIONS: Final = (
    _ask(
        EMPLOYMENT_AGENCY,
        _EVERYDAY,
        "Mein Arbeitsvertrag endet bald. Wann muss ich mich bei euch melden?",
        "text-arbeitslos-melden",
        "sgb-3-38",
    ),
    _ask(
        EMPLOYMENT_AGENCY,
        _LETTER_QUERY,
        "Arbeitslosmeldung persönlich elektronisch Arbeitslosengeld",
        "text-arbeitslos-melden",
        "sgb-3-141",
    ),
    _ask(
        EMPLOYMENT_AGENCY,
        _OTHER_WORDS,
        "Muss ich mich nach einem kurzen Zwischenjob wieder neu arbeitslos melden?",
        "text-arbeitslos-melden",
        "sgb-3-141",
    ),
    _ask(
        EMPLOYMENT_AGENCY,
        _EVERYDAY,
        "Ich habe selbst gekündigt. Wie lange bekomme ich kein Arbeitslosengeld?",
        "text-termine-und-sperrzeit",
        "sgb-3-159",
    ),
    _ask(
        EMPLOYMENT_AGENCY,
        _LETTER_QUERY,
        "Meldeaufforderung Meldeversäumnis Sperrzeit",
        "text-termine-und-sperrzeit",
        "sgb-3-309",
        "sgb-3-159",
    ),
    _ask(
        EMPLOYMENT_AGENCY,
        _OTHER_WORDS,
        "Bekomme ich das Busticket zum Gesprächstermin bezahlt?",
        "text-termine-und-sperrzeit",
        "sgb-3-309",
    ),
    _ask(
        EMPLOYMENT_AGENCY,
        _OTHER_WORDS,
        "Ich wurde schon mehrmals gesperrt. Kann mein Arbeitslosengeld ganz wegfallen?",
        "text-termine-und-sperrzeit",
        "sgb-3-161",
    ),
    _ask(
        EMPLOYMENT_AGENCY,
        _EVERYDAY,
        "Welche Papiere muss ich der Arbeitsagentur geben, wenn sie danach fragt?",
        "text-unterlagen-und-rueckzahlung",
        "sgb-1-60",
        "sgb-3-38",
    ),
    _ask(
        EMPLOYMENT_AGENCY,
        _LETTER_QUERY,
        "Anhörung Überzahlung Erstattung Arbeitslosengeld",
        "text-unterlagen-und-rueckzahlung",
        "sgb-10-24",
        "sgb-10-50",
    ),
    _ask(
        EMPLOYMENT_AGENCY,
        _OTHER_WORDS,
        "Auf meinem Konto ist zu viel Arbeitslosengeld. Muss ich es zurückgeben?",
        "text-unterlagen-und-rueckzahlung",
        "sgb-10-50",
    ),
    _ask(
        EMPLOYMENT_AGENCY,
        _EVERYDAY,
        "Der Bescheid der Arbeitsagentur ist falsch. Wie wehre ich mich?",
        "text-widerspruch",
        "sgg-84",
    ),
    _ask(
        EMPLOYMENT_AGENCY,
        _LETTER_QUERY,
        "Widerspruch Frist Form Agentur für Arbeit",
        "text-widerspruch",
        "sgg-84",
    ),
    _ask(
        EMPLOYMENT_AGENCY,
        _OTHER_WORDS,
        "Zählt meine Antwort auf die Anhörung schon als Einwand gegen den Bescheid?",
        "text-widerspruch",
    ),
    _ask(
        EMPLOYMENT_AGENCY,
        _OTHER_LANGUAGE,
        "When do I have to register as looking for a job?",
        "text-arbeitslos-melden",
        "sgb-3-38",
    ),
    # Says who gets the money, but not how much.
    _ask_without_answer(
        EMPLOYMENT_AGENCY,
        "Wie viel Prozent vom letzten Lohn beträgt das Arbeitslosengeld?",
        nearest_source="sgb-3-137",
    ),
    # Says that own work must be reported, but names no help for a start.
    _ask_without_answer(
        EMPLOYMENT_AGENCY,
        "Bekomme ich einen Gründungszuschuss, wenn ich mich selbstständig mache?",
        nearest_source="sgb-3-141",
    ),
)

HOUSING_BENEFIT_QUESTIONS: Final = (
    _ask(
        HOUSING_BENEFIT,
        _EVERYDAY,
        "Wie lange bekomme ich Wohngeld, und wann muss ich es neu beantragen?",
        "text-antrag-und-nachweise",
        "wogg-25",
        "wogg-22",
    ),
    _ask(
        HOUSING_BENEFIT,
        _LETTER_QUERY,
        "Wohngeldantrag Auskunftspflicht Haushaltsmitglieder Einkommen",
        "text-antrag-und-nachweise",
        "wogg-23",
    ),
    _ask(
        HOUSING_BENEFIT,
        _OTHER_WORDS,
        "Gibt es den Mietzuschuss auch, wenn ich schon Bürgergeld beziehe?",
        "text-antrag-und-nachweise",
        "wogg-7",
    ),
    _ask(
        HOUSING_BENEFIT,
        _EVERYDAY,
        "Meine Tochter ist ausgezogen. Muss ich das der Wohngeldstelle sagen?",
        "text-aenderungen-mitteilen",
        "wogg-27",
    ),
    _ask(
        HOUSING_BENEFIT,
        _LETTER_QUERY,
        "Mitteilungspflicht Einkommenserhöhung Wohngeld",
        "text-aenderungen-mitteilen",
        "wogg-27",
    ),
    _ask(
        HOUSING_BENEFIT,
        _OTHER_WORDS,
        "Ich ziehe in eine andere Stadt. Läuft der Mietzuschuss dann weiter?",
        "text-aenderungen-mitteilen",
        "wogg-28",
    ),
    _ask(
        HOUSING_BENEFIT,
        _EVERYDAY,
        "Mein Wohngeld wurde abgelehnt. Was kann ich machen?",
        "text-bescheid-und-widerspruch",
        "vwgo-70",
    ),
    _ask(
        HOUSING_BENEFIT,
        _LETTER_QUERY,
        "Widerspruch Wohngeldbescheid Frist",
        "text-bescheid-und-widerspruch",
        "vwgo-70",
    ),
    _ask(
        HOUSING_BENEFIT,
        _OTHER_WORDS,
        "Darf das Amt ausgezahlten Mietzuschuss wieder zurückholen?",
        "text-bescheid-und-widerspruch",
        "text-aenderungen-mitteilen",
        "sgb-10-50",
    ),
    _ask(
        HOUSING_BENEFIT,
        _OTHER_WORDS,
        "Bekommt auch der Eigentümer eines Hauses Wohngeld?",
        "text-antrag-und-nachweise",
        "wogg-3",
    ),
    _ask(
        HOUSING_BENEFIT,
        _OTHER_LANGUAGE,
        "আমার আয় বাড়লে কি Wohngeld অফিসকে জানাতে হবে?",
        "text-aenderungen-mitteilen",
        "wogg-27",
    ),
    # Says what the landlord must tell the office about the rent, but no deposit.
    _ask_without_answer(
        HOUSING_BENEFIT,
        "Wie viel Kaution darf mein Vermieter verlangen?",
        nearest_source="wogg-23",
    ),
    # Names other benefits that exclude this one, but no costs of school.
    _ask_without_answer(
        HOUSING_BENEFIT,
        "Wer bezahlt die Klassenfahrt meines Kindes?",
        nearest_source="wogg-7",
    ),
)

HOUSING_OFFICE_QUESTIONS: Final = (
    _ask(
        HOUSING_OFFICE,
        _EVERYDAY,
        "Wie komme ich an eine günstige Sozialwohnung?",
        "text-wohnberechtigungsschein",
        "wofg-27",
    ),
    _ask(
        HOUSING_OFFICE,
        _LETTER_QUERY,
        "Wohnberechtigungsschein Antrag Einkommensgrenze Wohnungsgröße",
        "text-wohnberechtigungsschein",
        "wofg-27",
        "wofg-9",
    ),
    _ask(
        HOUSING_OFFICE,
        _OTHER_WORDS,
        "Wie lange gilt das Papier, mit dem ich eine geförderte Wohnung mieten darf?",
        "text-wohnberechtigungsschein",
        "wofg-27",
    ),
    _ask(
        HOUSING_OFFICE,
        _EVERYDAY,
        "Ich habe keinen Wohnberechtigungsschein bekommen. Was kann ich tun?",
        "text-ablehnung-und-widerspruch",
        "vwgo-68",
        "vwgo-70",
    ),
    _ask(
        HOUSING_OFFICE,
        _LETTER_QUERY,
        "Ablehnung Wohnberechtigungsschein Widerspruchsfrist",
        "text-ablehnung-und-widerspruch",
        "vwgo-70",
    ),
    _ask(
        HOUSING_OFFICE,
        _OTHER_WORDS,
        "Wo beschwere ich mich, wenn das Amt Nein zum WBS sagt?",
        "text-ablehnung-und-widerspruch",
        "vwgo-70",
    ),
    _ask(
        HOUSING_OFFICE,
        _LAW_ONLY,
        "Wie hoch ist die Einkommensgrenze für einen Haushalt mit zwei Personen?",
        "wofg-9",
    ),
    # Names a home in Germany as a condition, but not how to register it.
    _ask_without_answer(
        HOUSING_OFFICE,
        "Wie melde ich meinen neuen Wohnsitz an?",
        nearest_source="wofg-27",
    ),
    # Lets the office look at a flat, but says nothing about damages.
    _ask_without_answer(
        HOUSING_OFFICE,
        "In meiner Wohnung ist Schimmel. Wer muss ihn entfernen?",
        nearest_source="wofg-32",
    ),
)

FAMILY_BENEFITS_QUESTIONS: Final = (
    _ask(
        FAMILY_BENEFITS,
        _EVERYDAY,
        "Welche Nummer vom Finanzamt brauche ich für das Kindergeld?",
        "text-kindergeld-beantragen",
        "estg-62",
        "estg-63",
    ),
    _ask(
        FAMILY_BENEFITS,
        _LETTER_QUERY,
        "Kindergeldantrag rückwirkende Auszahlung sechs Monate",
        "text-kindergeld-beantragen",
        "estg-70",
    ),
    _ask(
        FAMILY_BENEFITS,
        _OTHER_WORDS,
        "Wir haben ein Baby bekommen. Kann ich das Geld dafür online beantragen?",
        "text-kindergeld-beantragen",
        "estg-67",
    ),
    _ask(
        FAMILY_BENEFITS,
        _FIRST_MONTHS,
        "Bekomme ich als EU-Bürgerin in den ersten drei Monaten Kindergeld?",
        "text-kindergeld-beantragen",
    ),
    _ask(
        FAMILY_BENEFITS,
        _FIRST_MONTHS,
        "Kindergeld Unionsbürger erste drei Monate Ausschluss",
        "text-kindergeld-beantragen",
    ),
    _ask(
        FAMILY_BENEFITS,
        _FIRST_MONTHS,
        "Ich bin vor sechs Wochen aus Rumänien gekommen und suche noch Arbeit. "
        "Steht mir Kindergeld zu?",
        "text-kindergeld-beantragen",
    ),
    _ask(
        FAMILY_BENEFITS,
        _FIRST_MONTHS,
        "Müssen neu zugezogene Familien aus der EU ein Vierteljahr auf das "
        "Kindergeld warten?",
        "text-kindergeld-beantragen",
    ),
    _ask(
        FAMILY_BENEFITS,
        _EVERYDAY,
        "Mein Sohn hat die Ausbildung abgebrochen. Muss ich das melden?",
        "text-aenderungen-und-rueckzahlung",
        "text-kindergeld-beantragen",
        "estg-68",
    ),
    _ask(
        FAMILY_BENEFITS,
        _LETTER_QUERY,
        "Aufhebung Kindergeldfestsetzung Rückforderung",
        "text-aenderungen-und-rueckzahlung",
        "estg-70",
        "ao-37",
    ),
    _ask(
        FAMILY_BENEFITS,
        _OTHER_WORDS,
        "Mir wurde zu viel Kindergeld überwiesen. Muss ich es zurückgeben?",
        "text-aenderungen-und-rueckzahlung",
        "ao-37",
    ),
    _ask(
        FAMILY_BENEFITS,
        _EVERYDAY,
        "Mein Lohn reicht nicht für die Kinder. Gibt es extra Geld zum Kindergeld?",
        "text-kinderzuschlag",
        "bkgg-6a",
    ),
    _ask(
        FAMILY_BENEFITS,
        _LETTER_QUERY,
        "Kinderzuschlag Mindesteinkommen Bewilligungszeitraum",
        "text-kinderzuschlag",
        "bkgg-6a",
    ),
    _ask(
        FAMILY_BENEFITS,
        _OTHER_WORDS,
        "Wie viel muss ein Elternpaar verdienen, damit es die Zusatzleistung bekommt?",
        "text-kinderzuschlag",
        "bkgg-6a",
    ),
    _ask(
        FAMILY_BENEFITS,
        _EVERYDAY,
        "Die Familienkasse hat Kindergeld abgelehnt. Wie kann ich mich wehren?",
        "text-einspruch-und-widerspruch",
        "text-aenderungen-und-rueckzahlung",
        "ao-355",
    ),
    _ask(
        FAMILY_BENEFITS,
        _LETTER_QUERY,
        "Einspruchsfrist Kindergeldbescheid",
        "text-einspruch-und-widerspruch",
        "text-aenderungen-und-rueckzahlung",
        "ao-355",
    ),
    _ask(
        FAMILY_BENEFITS,
        _OTHER_WORDS,
        "Welchen Rechtsbehelf gibt es gegen einen Bescheid über Kinderzuschlag?",
        "text-einspruch-und-widerspruch",
        "sgg-84",
    ),
    _ask(
        FAMILY_BENEFITS,
        _LAW_ONLY,
        "Wie viel Kindergeld gibt es jeden Monat für ein Kind?",
        "estg-66",
    ),
    _ask(
        FAMILY_BENEFITS,
        _OTHER_LANGUAGE,
        "For how many past months can I still get child benefit when I apply late?",
        "text-kindergeld-beantragen",
        "estg-70",
    ),
    # Names both benefits only as offices that may get data.
    _ask_without_answer(
        FAMILY_BENEFITS,
        "Wie lange bekomme ich Elterngeld?",
        nearest_source="estg-68",
    ),
    _ask_without_answer(
        FAMILY_BENEFITS,
        "Wie beantrage ich Unterhaltsvorschuss?",
        nearest_source="estg-68",
    ),
)

SEARCH_QUESTIONS: Final = (
    *HEALTH_INSURANCE_QUESTIONS,
    *JOBCENTER_QUESTIONS,
    *EMPLOYMENT_AGENCY_QUESTIONS,
    *HOUSING_BENEFIT_QUESTIONS,
    *HOUSING_OFFICE_QUESTIONS,
    *FAMILY_BENEFITS_QUESTIONS,
)
