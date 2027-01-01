"""The invented questions of `try_source_search.py`, with their right sources (T-193).

They were written before any real vector existed, and nothing here changes after the
first paid call: a wrong expectation is reported, and its result still counts.

The questions come from the topics, not from sentences of the texts. They hold no
personal data.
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
    """

    authority: str
    form: QuestionForm
    text: str
    right_sources: frozenset[str]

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


_EVERYDAY = QuestionForm.EVERYDAY
_LETTER_QUERY = QuestionForm.LETTER_QUERY
_OTHER_WORDS = QuestionForm.OTHER_WORDS
_LAW_ONLY = QuestionForm.LAW_ONLY
_OTHER_LANGUAGE = QuestionForm.OTHER_LANGUAGE
_FIRST_MONTHS = QuestionForm.FIRST_MONTHS
_WITHOUT_ANSWER = QuestionForm.WITHOUT_ANSWER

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
    _ask(
        HEALTH_INSURANCE,
        _WITHOUT_ANSWER,
        "Zahlt die Krankenkasse eine professionelle Zahnreinigung?",
    ),
    _ask(
        HEALTH_INSURANCE,
        _WITHOUT_ANSWER,
        "Wie bekomme ich eine neue Gesundheitskarte, wenn ich sie verloren habe?",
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
    ),
    _ask(
        JOBCENTER,
        _OTHER_WORDS,
        "Wie viel Geld wird gestrichen, wenn ich öfter nicht zum Gespräch komme?",
        "text-termine",
        "sgb-2-32",
    ),
    _ask(
        JOBCENTER,
        _EVERYDAY,
        "Ich habe eine Arbeit abgelehnt. Bekomme ich jetzt weniger Geld?",
        "text-kuerzung-bei-pflichtverletzung",
        "sgb-2-31",
        "sgb-2-31a",
    ),
    _ask(
        JOBCENTER,
        _LETTER_QUERY,
        "Pflichtverletzung Leistungsminderung Dauer Beginn",
        "text-kuerzung-bei-pflichtverletzung",
        "sgb-2-31a",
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
        "sgb-1-60",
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
        "sgb-10-50",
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
    _ask(
        JOBCENTER,
        _WITHOUT_ANSWER,
        "Bezahlt mir das Jobcenter den Führerschein?",
    ),
    _ask(
        JOBCENTER,
        _WITHOUT_ANSWER,
        "Wie viel Vermögen darf ich behalten, wenn ich Bürgergeld bekomme?",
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
        "sgb-3-137",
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
        _EVERYDAY,
        "Welche Papiere muss ich der Arbeitsagentur geben, wenn sie danach fragt?",
        "text-unterlagen-und-rueckzahlung",
        "sgb-1-60",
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
    _ask(
        EMPLOYMENT_AGENCY,
        _WITHOUT_ANSWER,
        "Wie viel Prozent vom letzten Lohn beträgt das Arbeitslosengeld?",
    ),
    _ask(
        EMPLOYMENT_AGENCY,
        _WITHOUT_ANSWER,
        "Bekomme ich einen Gründungszuschuss, wenn ich mich selbstständig mache?",
    ),
)

HOUSING_BENEFIT_QUESTIONS: Final = (
    _ask(
        HOUSING_BENEFIT,
        _EVERYDAY,
        "Wie lange bekomme ich Wohngeld, und wann muss ich es neu beantragen?",
        "text-antrag-und-nachweise",
        "wogg-25",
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
        _LAW_ONLY,
        "Bekommt auch der Eigentümer eines Hauses Wohngeld?",
        "wogg-3",
    ),
    _ask(
        HOUSING_BENEFIT,
        _OTHER_LANGUAGE,
        "আমার আয় বাড়লে কি Wohngeld অফিসকে জানাতে হবে?",
        "text-aenderungen-mitteilen",
        "wogg-27",
    ),
    _ask(
        HOUSING_BENEFIT,
        _WITHOUT_ANSWER,
        "Wie viel Kaution darf mein Vermieter verlangen?",
    ),
    _ask(
        HOUSING_BENEFIT,
        _WITHOUT_ANSWER,
        "Wer bezahlt die Klassenfahrt meines Kindes?",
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
        "vwgo-68",
        "vwgo-70",
    ),
    _ask(
        HOUSING_OFFICE,
        _LAW_ONLY,
        "Wie hoch ist die Einkommensgrenze für einen Haushalt mit zwei Personen?",
        "wofg-9",
    ),
    _ask(
        HOUSING_OFFICE,
        _WITHOUT_ANSWER,
        "Wie melde ich meinen neuen Wohnsitz an?",
    ),
    _ask(
        HOUSING_OFFICE,
        _WITHOUT_ANSWER,
        "In meiner Wohnung ist Schimmel. Wer muss ihn entfernen?",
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
    _ask(
        FAMILY_BENEFITS,
        _WITHOUT_ANSWER,
        "Wie lange bekomme ich Elterngeld?",
    ),
    _ask(
        FAMILY_BENEFITS,
        _WITHOUT_ANSWER,
        "Wie beantrage ich Unterhaltsvorschuss?",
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
