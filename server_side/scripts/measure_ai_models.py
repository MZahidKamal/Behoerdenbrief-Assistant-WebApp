"""Measure the candidate AI models on Google Cloud with real calls (T-142).

EVERY RUN COSTS MONEY. It is never part of CI. It stops before call 150 and
before the estimated cost reaches 0.70 EUR, counted over all runs that use the
same output folder.

It runs inside the server container, because only there the settings exist:

    docker compose cp server_side/scripts/measure_ai_models.py server:/tmp/
    docker compose cp <folder with the images> server:/tmp/letters
    docker compose exec -T -e PYTHONPATH=/app server \
        python /tmp/measure_ai_models.py text /tmp/letters /tmp/measurement

The images are the pictures of `INVENTED_LETTERS`: `letter_1.png`,
`letter_2.jpg` and `letter_3.jpg`. All texts here are invented.

It never prints a setting, a token or the text of a provider error, because
these can name the project. An error shows only its class and HTTP status.
"""

import argparse
import base64
import json
import math
import threading
import time
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

import httpx
from google import genai
from google.auth.transport.requests import Request
from google.genai import errors, types
from google.oauth2 import service_account

from app.core.config import load_settings
from app.features.knowledge.tools import SEARCH_OFFICIAL_SOURCES_TOOL
from app.features.letters.letter_explanation import build_letter_explanation_request
from app.features.letters.letter_reading import (
    build_letter_reading_request,
    read_letter_answer,
)
from app.integrations.llm.base import (
    LlmAnswerEndReason,
    LlmImagePart,
    LlmImageType,
    LlmRequest,
    LlmResult,
    LlmTextPart,
    LlmUserMessage,
)
from app.integrations.llm.prompt_files import PromptStep, load_prompt_file
from app.integrations.llm.tools import StepTools

MAX_CALLS: Final = 150
MAX_COST_IN_EUR: Final = 0.70
CALLS_AT_THE_SAME_TIME: Final = 6
TIMEOUT_IN_SECONDS: Final = 60
# Enough for one page, and a small worst case for the cost.
MAX_OUTPUT_TOKENS: Final = 8_000
EMBEDDING_DIMENSION: Final = 768
SIGN_IN_SCOPE: Final = "https://www.googleapis.com/auth/cloud-platform"

TEXT_MODELS: Final = ("gemini-3.5-flash", "gemini-3.8-flash")
CLAUDE_MODEL: Final = "claude-sonnet-5-6"
EMBEDDING_LOCATIONS: Final = {
    "gemini-embedding-001": ("europe-west3", "eu", "europe-west1", "europe-west4"),
    "gemini-embedding-2": ("europe-west3", "eu"),
}
EMBEDDING_TOKENS_PER_TEXT: Final = {
    "gemini-embedding-001": 2_048,
    "gemini-embedding-2": 8_192,
}

# USD for one million input and output tokens in the EU, from January 2027 on,
# read on 2026-12-27. One USD counts as one EUR, so the estimate is too high.
# The EU part of the embedding prices was not confirmed; it is a careful guess.
PRICES: Final = {
    "gemini-3.5-flash": (1.65, 9.90),
    "gemini-3.8-flash": (1.65, 8.25),
    "gemini-embedding-001": (0.17, 0.0),
    "gemini-embedding-2": (0.22, 0.0),
    CLAUDE_MODEL: (2.20, 11.00),
}


@dataclass(frozen=True, kw_only=True)
class InventedLetter:
    """A letter of an office that does not exist, and what a model must find."""

    image_name: str
    text: str
    deadline: str
    expected_texts: tuple[str, ...]


INVENTED_LETTERS: Final = (
    InventedLetter(
        image_name="letter_1.png",
        text=(
            "Jobcenter Musterstadt\nAbteilung Leistung\nBeispielweg 12\n"
            "12345 Musterstadt\n\nFrau\nErika Beispiel\nTestgasse 3\n"
            "12345 Musterstadt\n\nBG-Nummer: 98765//0004321\n"
            "Musterstadt, 14.12.2026\n\nAufforderung zur Mitwirkung\n\n"
            "Sehr geehrte Frau Beispiel,\n\n"
            "Sie haben Leistungen zur Sicherung des Lebensunterhalts beantragt.\n"
            "Für die Entscheidung fehlen noch Unterlagen:\n"
            "- Kontoauszüge der letzten drei Monate\n"
            "- die aktuelle Mietbescheinigung\n\n"
            "Bitte reichen Sie die Unterlagen bis zum 15.01.2027 ein.\n"
            "Wenn Sie bis dahin nicht antworten, können die Leistungen ganz\n"
            "versagt werden (§§ 60, 66 SGB I).\n\n"
            "Mit freundlichen Grüßen\nIm Auftrag\nM. Vorlage"
        ),
        deadline="2027-01-15",
        expected_texts=("98765//0004321", "Mietbescheinigung", "§§ 60, 66 SGB I"),
    ),
    InventedLetter(
        image_name="letter_2.jpg",
        text=(
            "Beispiel-Krankenkasse\nBeitragsservice\nMusterallee 7\n"
            "54321 Beispielstadt\n\nHerrn\nMax Muster\nProbestraße 21\n"
            "54321 Beispielstadt\n\nVersichertennummer: X123456789\n"
            "Aktenzeichen: BS-2026/4711-08\n"
            "Beispielstadt, 10.12.2026\n\nMahnung: offene Beiträge\n\n"
            "Sehr geehrter Herr Muster,\n\n"
            "auf Ihrem Beitragskonto fehlen folgende Beträge:\n"
            "Beitrag Oktober 2026: 187,43 €\n"
            "Beitrag November 2026: 187,43 €\n"
            "Säumniszuschlag: 3,50 €\n"
            "Gesamtbetrag: 378,36 €\n\n"
            "Überweisen Sie den Gesamtbetrag bis spätestens 04.01.2027.\n"
            "Können Sie nicht alles auf einmal zahlen? Dann beantragen Sie\n"
            "bitte vor diesem Tag eine Ratenzahlung.\n\n"
            "Mit freundlichen Grüßen\nIhre Beispiel-Krankenkasse"
        ),
        deadline="2027-01-04",
        expected_texts=("X123456789", "BS-2026/4711-08", "378,36 €", "187,43 €"),
    ),
    InventedLetter(
        image_name="letter_3.jpg",
        text=(
            "Familienkasse Musterland\nPostfach 10 20 30\n67890 Musterhausen\n\n"
            "Frau\nAnna Probe\nVorlagenring 8 b\n67890 Musterhausen\n\n"
            "Kindergeldnummer: 123FK456789\nIhr Zeichen: --\n"
            "Musterhausen, 17.12.2026\n\nBescheid über Kindergeld\n\n"
            "Sehr geehrte Frau Probe,\n\n"
            "für Ihr Kind Tim wird Kindergeld ab Januar 2027 in Höhe von\n"
            "monatlich 259,00 € festgesetzt.\n"
            "Für Oktober 2026 besteht kein Anspruch. Der Betrag von 255,00 €\n"
            "ist bis zum 29.01.2027 zu erstatten.\n\n"
            "Rechtsbehelfsbelehrung\n"
            "Gegen diesen Bescheid ist der Einspruch zulässig. Er ist innerhalb\n"
            "eines Monats nach Bekanntgabe schriftlich einzulegen.\n\n"
            "Mit freundlichen Grüßen\nIhre Familienkasse"
        ),
        deadline="2027-01-29",
        expected_texts=("123FK456789", "259,00 €", "255,00 €"),
    ),
)

SOURCE_TITLE: Final = "Merkblatt Leistungen für Familien und Arbeitsuchende"
# Pairs of a chunk and a question in other words. The topics are close to each
# other on purpose, so a weak model finds the wrong one.
INVENTED_CHUNKS_WITH_QUESTIONS: Final = (
    (
        "Widerspruch. Gegen einen Bescheid können Sie innerhalb eines Monats nach "
        "Bekanntgabe Widerspruch einlegen. Der Widerspruch muss schriftlich oder zur "
        "Niederschrift bei der Stelle eingehen, die den Bescheid erlassen hat.",
        "Wie lange kann ich mich gegen eine Entscheidung des Amtes wehren?",
    ),
    (
        "Überprüfungsantrag. Ist ein Bescheid bereits bestandskräftig, können Sie "
        "nach § 44 SGB X seine Überprüfung beantragen. Leistungen werden dann "
        "höchstens für ein Jahr rückwirkend erbracht.",
        "Die Frist ist vorbei, aber der alte Bescheid war falsch. Geht noch etwas?",
    ),
    (
        "Mitwirkungspflichten. Wer Sozialleistungen beantragt, muss alle Tatsachen "
        "angeben, die für die Leistung erheblich sind, und Beweisurkunden vorlegen. "
        "Fehlt die Mitwirkung, kann die Leistung ganz oder teilweise versagt werden.",
        "Was passiert, wenn ich die verlangten Papiere nicht schicke?",
    ),
    (
        "Veränderungen mitteilen. Änderungen in den persönlichen oder "
        "wirtschaftlichen Verhältnissen, etwa eine Arbeitsaufnahme oder ein Umzug, "
        "sind unverzüglich und unaufgefordert mitzuteilen.",
        "Ich habe einen neuen Job angefangen. Muss ich das melden?",
    ),
    (
        "Kosten der Unterkunft und Heizung. Bedarfe für Unterkunft und Heizung "
        "werden in Höhe der tatsächlichen Aufwendungen anerkannt, soweit diese "
        "angemessen sind. Vor einem Umzug soll die Zusicherung eingeholt werden.",
        "Zahlt das Jobcenter meine ganze Miete?",
    ),
    (
        "Wohngeld. Wohngeld ist ein Zuschuss zur Miete für Haushalte mit geringem "
        "Einkommen. Wer Bürgergeld oder Grundsicherung erhält, ist vom Wohngeld "
        "ausgeschlossen, weil die Kosten der Wohnung dort schon berücksichtigt sind.",
        "Ich arbeite, verdiene aber wenig. Gibt es Hilfe für die Wohnung?",
    ),
    (
        "Kinderzuschlag. Eltern, deren Einkommen für sie selbst, aber nicht für die "
        "ganze Familie reicht, können Kinderzuschlag erhalten. Er wird zusätzlich zum "
        "Kindergeld gezahlt und für sechs Monate bewilligt.",
        "Unser Lohn reicht nicht für die Kinder. Was gibt es neben dem Kindergeld?",
    ),
    (
        "Kindergeld für volljährige Kinder. Über das 18. Lebensjahr hinaus wird "
        "Kindergeld bis zur Vollendung des 25. Lebensjahres gezahlt, solange das Kind "
        "für einen Beruf ausgebildet wird.",
        "Meine Tochter ist 20 und studiert. Bekomme ich weiter Geld für sie?",
    ),
    (
        "Familienversicherung. Ehegatten und Kinder sind beitragsfrei mitversichert, "
        "wenn ihr regelmäßiges Gesamteinkommen die Grenze nicht überschreitet und sie "
        "nicht hauptberuflich selbstständig sind.",
        "Kann meine Frau ohne eigenen Beitrag in meine Krankenkasse?",
    ),
    (
        "Ratenzahlung und Stundung. Kann eine Forderung nicht auf einmal beglichen "
        "werden, ist auf Antrag eine Stundung oder Zahlung in Teilbeträgen möglich, "
        "wenn die sofortige Einziehung eine erhebliche Härte wäre.",
        "Ich kann die Rückforderung nicht sofort bezahlen. Was kann ich tun?",
    ),
)
LONG_TEXT_SENTENCE: Final = (
    "Leistungsberechtigte müssen Änderungen der Verhältnisse unverzüglich mitteilen. "
)


class BudgetReachedError(Exception):
    """The next call could go over the limit of calls or of cost."""


class CallBudget:
    """Counts calls and money over all runs, and stops before the limits."""

    def __init__(self, state_file: Path) -> None:
        self._state_file = state_file
        self._changed = threading.Condition()
        self._reserved_cost = 0.0
        self.call_count = 0
        self.cost = 0.0
        if state_file.exists():
            state = json.loads(state_file.read_text(encoding="utf-8"))
            self.call_count = int(state["call_count"])
            self.cost = float(state["cost"])

    def reserve(self, highest_cost: float) -> None:
        """Wait until the worst case of a call fits, or refuse the call.

        Args:
            highest_cost: What the call can cost at most, in EUR.

        Raises:
            BudgetReachedError: The call does not fit.
        """
        with self._changed:
            while self.cost + self._reserved_cost + highest_cost > MAX_COST_IN_EUR:
                # Other calls are open and usually cost less than their worst case.
                if self._reserved_cost < 1e-9:
                    raise BudgetReachedError
                self._changed.wait()
            if self.call_count >= MAX_CALLS:
                raise BudgetReachedError
            self.call_count += 1
            self._reserved_cost += highest_cost
            self._save()

    def settle(self, reserved_cost: float, real_cost: float) -> None:
        """Replace the worst case of a finished call by its real cost.

        Args:
            reserved_cost: The same value as for `reserve`.
            real_cost: The cost from the token counts of the answer.
        """
        with self._changed:
            self._reserved_cost -= reserved_cost
            self.cost += real_cost
            self._save()
            self._changed.notify_all()

    def _save(self) -> None:
        state = {"call_count": self.call_count, "cost": self.cost}
        self._state_file.write_text(json.dumps(state), encoding="utf-8")


def calculate_cost(model: str, input_tokens: float, output_tokens: float) -> float:
    """Estimate the price of a call.

    Args:
        model: The model that answered.
        input_tokens: The tokens that it read.
        output_tokens: The tokens that it wrote, with its thinking.

    Returns:
        The price in EUR, rather too high than too low.
    """
    input_price, output_price = PRICES[model]
    return (input_tokens * input_price + output_tokens * output_price) / 1_000_000


class Measurement:
    """Makes the calls and collects one table row for each of them."""

    def __init__(self, output_folder: Path) -> None:
        settings = load_settings(environment_file=None)
        if (
            settings.google_cloud_project is None
            or settings.google_cloud_credentials_json is None
        ):
            raise SystemExit("The Google Cloud settings are missing.")
        self._project = settings.google_cloud_project.get_secret_value()
        self._credentials: Any = service_account.Credentials.from_service_account_info(  # type: ignore[no-untyped-call]
            json.loads(settings.google_cloud_credentials_json.get_secret_value()),
            scopes=[SIGN_IN_SCOPE],
        )
        # Before the threads start, so they all use the same access token.
        self._credentials.refresh(Request())
        self._clients: dict[str, genai.Client] = {}
        self._output_folder = output_folder
        self.budget = CallBudget(output_folder / "budget.json")
        self.rows: list[dict[str, object]] = []
        self.answers: list[dict[str, object]] = []

    def get_client(self, location: str) -> genai.Client:
        """Give the one client of a location.

        Args:
            location: The place where the model runs.

        Returns:
            The client. It makes exactly one try for each call.
        """
        if location not in self._clients:
            self._clients[location] = genai.Client(
                vertexai=True,
                project=self._project,
                location=location,
                credentials=self._credentials,
                http_options=types.HttpOptions(timeout=TIMEOUT_IN_SECONDS * 1_000),
            )
        return self._clients[location]

    def _call[ResponseType](
        self,
        row: dict[str, object],
        model: str,
        highest_cost: float,
        send: Callable[[], ResponseType],
        read_tokens: Callable[[ResponseType], tuple[float, float]],
    ) -> ResponseType | None:
        self.rows.append(row)
        try:
            self.budget.reserve(highest_cost)
        except BudgetReachedError:
            row["result"] = "not sent: limit of the measurement"
            return None

        # An unknown end, for example a timeout, counts with its worst case.
        real_cost = highest_cost
        start_time = time.monotonic()
        try:
            response = send()
            input_tokens, output_tokens = read_tokens(response)
            real_cost = calculate_cost(model, input_tokens, output_tokens)
            row |= {"result": "ok", "input": input_tokens, "output": output_tokens}
        except errors.APIError as error:
            row["result"] = f"{type(error).__name__} {error.code}"
            if 400 <= error.code < 500:
                real_cost = 0.0
            return None
        except httpx.HTTPStatusError as error:
            row["result"] = f"HTTP status {error.response.status_code}"
            real_cost = 0.0
            return None
        except Exception as error:
            row["result"] = type(error).__name__
            return None
        finally:
            row["seconds"] = round(time.monotonic() - start_time, 1)
            self.budget.settle(highest_cost, real_cost)
        return response

    def generate(
        self,
        check: str,
        model: str,
        location: str,
        contents: list[types.Content],
        config: types.GenerateContentConfig,
    ) -> types.GenerateContentResponse | None:
        """Send one request to a text model.

        Args:
            check: What the call measures, for the table.
            model: The model.
            location: The place where the model runs.
            contents: The messages.
            config: The settings of the call.

        Returns:
            The answer; `None` after an error, which then stands in the table.
        """
        row: dict[str, object] = {"check": check, "model": model, "location": location}
        # The SDK could send more calls by itself, and nobody would count them.
        config = config.model_copy(
            update={
                "automatic_continuation": False,
                "automatic_function_calling": types.AutomaticFunctionCallingConfig(
                    disable=True
                ),
            }
        )
        # A page image has a few thousand tokens at most.
        highest_cost = calculate_cost(
            model, 10_000, config.max_output_tokens or MAX_OUTPUT_TOKENS
        )

        def read_tokens(response: types.GenerateContentResponse) -> tuple[float, float]:
            usage = (
                response.usage_metadata or types.GenerateContentResponseUsageMetadata()
            )
            thinking_tokens = usage.thoughts_token_count or 0
            candidates = response.candidates or []
            feedback = response.prompt_feedback
            row["thinking"] = thinking_tokens
            row["end"] = (
                str(candidates[0].finish_reason)
                if candidates
                else f"no answer, {feedback.block_reason if feedback else None}"
            )
            return (
                usage.prompt_token_count or 0,
                (usage.candidates_token_count or 0) + thinking_tokens,
            )

        return self._call(
            row,
            model,
            highest_cost,
            lambda: self.get_client(location).models.generate_content(
                model=model, contents=list(contents), config=config
            ),
            read_tokens,
        )

    def embed(
        self,
        check: str,
        model: str,
        location: str,
        texts: list[str],
        **options: Any,
    ) -> types.EmbedContentResponse | None:
        """Send texts to an embedding model, one vector for each text.

        Args:
            check: What the call measures, for the table.
            model: The model.
            location: The place where the model runs.
            texts: The texts.
            **options: More fields of the settings, such as the task type.

        Returns:
            The vectors; `None` after an error.
        """
        row: dict[str, object] = {"check": check, "model": model, "location": location}
        # Without a token count from the provider, 2 characters are one token.
        careful_token_count = sum(len(text) for text in texts) / 2
        config = types.EmbedContentConfig(
            auto_truncate=False,
            **{"output_dimensionality": EMBEDDING_DIMENSION, **options},
        )

        def read_tokens(response: types.EmbedContentResponse) -> tuple[float, float]:
            token_counts = read_token_counts(response)
            usage = response.usage_metadata
            row["note"] = f"{len(token_counts)} vectors"
            if token_counts and None not in token_counts:
                row["note"] = f"{row['note']}, a token count for each text"
                return sum(count or 0 for count in token_counts), 0
            if usage is not None and usage.prompt_token_count is not None:
                row["note"] = f"{row['note']}, one token count for the request"
                return usage.prompt_token_count, 0
            row["note"] = f"{row['note']}, tokens only estimated"
            return careful_token_count, 0

        contents = [types.Content(parts=[types.Part(text=text)]) for text in texts]
        return self._call(
            row,
            model,
            calculate_cost(model, careful_token_count, 0),
            lambda: self.get_client(location).models.embed_content(
                model=model, contents=list(contents), config=config
            ),
            read_tokens,
        )

    def ask_claude(self, system_prompt: str, image: LlmImagePart) -> None:
        """Send one page to the fallback model over REST, without its own SDK.

        Args:
            system_prompt: The instructions of the letter reading.
            image: The page.
        """
        row: dict[str, object] = {
            "check": "letter reading without a schema",
            "model": CLAUDE_MODEL,
            "location": "eu",
        }
        # The model answers with 400 when `temperature` is in the request.
        body = {
            "anthropic_version": "2026-10-21",
            "max_tokens": MAX_OUTPUT_TOKENS,
            "system": system_prompt,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "image",
                            "source": {
                                "type": "base64",
                                "media_type": image.image_type.value,
                                "data": base64.b64encode(image.image_content).decode(),
                            },
                        }
                    ],
                }
            ],
        }

        def send() -> dict[str, Any]:
            response = httpx.post(
                "https://aiplatform.eu.rep.googleapis.com/v1/projects/"
                f"{self._project}/locations/eu/publishers/anthropic/models/"
                f"{CLAUDE_MODEL}:rawPredict",
                headers={"Authorization": f"Bearer {self._credentials.token}"},
                json=body,
                timeout=TIMEOUT_IN_SECONDS,
            )
            response.raise_for_status()
            answer: dict[str, Any] = response.json()
            return answer

        def read_tokens(answer: dict[str, Any]) -> tuple[float, float]:
            row["end"] = answer["stop_reason"]
            return answer["usage"]["input_tokens"], answer["usage"]["output_tokens"]

        answer = self._call(
            row,
            CLAUDE_MODEL,
            calculate_cost(CLAUDE_MODEL, 10_000, MAX_OUTPUT_TOKENS),
            send,
            read_tokens,
        )
        if answer is not None:
            text = "".join(part.get("text", "") for part in answer["content"])
            self.save_answer("letter reading", CLAUDE_MODEL, text)

    def save_answer(self, name: str, model: str, text: str | None) -> None:
        """Keep an answer, so a person can judge it. The letters are invented.

        Args:
            name: What was asked.
            model: The model that answered.
            text: The answer.
        """
        self.answers.append({"name": name, "model": model, "answer": text})

    def write_report(self, part_name: str) -> None:
        """Write the table and the answers, and print the table.

        Args:
            part_name: The measured part, used in the file names.
        """
        columns = (
            "model location check result end input output thinking seconds note"
        ).split()
        lines = [f"| {' | '.join(columns)} |", "|" + "---|" * len(columns)]
        for row in sorted(self.rows, key=lambda row: str(row["model"])):
            cells = (str(row.get(column, "")) for column in columns)
            lines.append(f"| {' | '.join(cells)} |")
        lines.append(
            f"\nAll runs: {self.budget.call_count} calls, "
            f"estimated {self.budget.cost:.4f} EUR."
        )
        table = "\n".join(lines)
        print(table)
        table_file = self._output_folder / f"{part_name}_table.md"
        table_file.write_text(table, encoding="utf-8")
        answers_text = json.dumps(self.answers, ensure_ascii=False, indent=1)
        answers_file = self._output_folder / f"{part_name}_answers.json"
        answers_file.write_text(answers_text, encoding="utf-8")


def read_token_counts(response: types.EmbedContentResponse) -> list[float | None]:
    """Read the token count of each text, when the provider gives it.

    Args:
        response: The answer of an embedding model.

    Returns:
        One count for each vector.
    """
    return [
        embedding.statistics.token_count if embedding.statistics else None
        for embedding in response.embeddings or []
    ]


def read_vectors(response: types.EmbedContentResponse | None) -> list[list[float]]:
    """Read the vectors of an answer.

    Args:
        response: The answer; `None` after an error.

    Returns:
        The vectors, empty after an error.
    """
    if response is None:
        return []
    return [embedding.values or [] for embedding in response.embeddings or []]


def calculate_similarity(first: list[float], second: list[float]) -> float:
    """Calculate the cosine similarity, as the database does it.

    Args:
        first: A vector.
        second: A vector of the same length.

    Returns:
        A value from -1 to 1.
    """
    product = sum(a * b for a, b in zip(first, second, strict=True))
    return product / (math.hypot(*first) * math.hypot(*second))


def read_image(image_folder: Path, letter: InventedLetter) -> LlmImagePart:
    """Read the picture of a letter.

    Args:
        image_folder: The folder with the pictures.
        letter: The letter.

    Returns:
        The image part for a request.
    """
    is_png = letter.image_name.endswith(".png")
    return LlmImagePart(
        image_type=LlmImageType.PNG if is_png else LlmImageType.JPEG,
        image_content=(image_folder / letter.image_name).read_bytes(),
    )


def build_gemini_call(
    request: LlmRequest, thinking_level: types.ThinkingLevel | None
) -> tuple[list[types.Content], types.GenerateContentConfig]:
    """Translate one of our real requests into the form of the SDK.

    Args:
        request: The request of a step. It has only its user message.
        thinking_level: How much the model thinks; `None` for its default.

    Returns:
        The messages and the settings.
    """
    user_message = request.messages[0]
    if not isinstance(user_message, LlmUserMessage):
        raise TypeError("The first message must be the user message.")
    parts = [
        types.Part(text=part.text)
        if isinstance(part, LlmTextPart)
        else types.Part.from_bytes(
            data=part.image_content, mime_type=part.image_type.value
        )
        for part in user_message.parts
    ]
    config = types.GenerateContentConfig(
        system_instruction=request.system_prompt,
        temperature=request.temperature,
        max_output_tokens=min(request.max_output_tokens, MAX_OUTPUT_TOKENS),
        response_mime_type="application/json",
        response_json_schema=request.answer_json_schema,
        thinking_config=(
            types.ThinkingConfig(thinking_level=thinking_level)
            if thinking_level is not None
            else None
        ),
    )
    return [types.Content(role="user", parts=parts)], config


def build_question(text: str) -> list[types.Content]:
    """Build a message with one text.

    Args:
        text: The question.

    Returns:
        The messages of the request.
    """
    return [types.Content(role="user", parts=[types.Part(text=text)])]


def measure_letter_reading(
    measurement: Measurement, model: str, location: str, image_folder: Path
) -> list[Callable[[], None]]:
    """Prepare the reading of the three letters with our real prompt and checks.

    Args:
        measurement: Makes the calls.
        model: The text model.
        location: A place where the model works.
        image_folder: The folder with the pictures.

    Returns:
        One job for each letter.
    """
    prompt_file = load_prompt_file(PromptStep.LETTER_READING, 1)

    def read_letter(letter: InventedLetter) -> None:
        image = read_image(image_folder, letter)
        contents, config = build_gemini_call(
            build_letter_reading_request([image], prompt_file), types.ThinkingLevel.LOW
        )
        name = f"letter reading {letter.image_name}, thinking LOW"
        response = measurement.generate(name, model, location, contents, config)
        if response is None:
            return
        measurement.save_answer(name, model, response.text)

        # The same checks as in the app: wrong form, dropped values, right values.
        try:
            result = read_letter_answer(
                LlmResult(
                    text=response.text or "",
                    input_tokens=0,
                    output_tokens=0,
                    end_reason=LlmAnswerEndReason.COMPLETE,
                )
            )
        except Exception as error:
            note = f"our check refuses it: {type(error).__name__}"
        else:
            read_dates = [str(deadline.date) for deadline in result.header.deadlines]
            missing_count = sum(
                expected not in result.extracted_text
                for expected in letter.expected_texts
            )
            deadline_result = "right" if letter.deadline in read_dates else "wrong"
            note = (
                f"schema ok, deadline {deadline_result}, "
                f"{len(result.header.reference_numbers)} reference numbers, "
                f"{missing_count} expected texts missing, dropped "
                f"{result.dropped_deadline_count}+{result.dropped_reference_number_count}"
            )
        measurement.save_answer(f"check of {name}", model, note)

    return [lambda letter=letter: read_letter(letter) for letter in INVENTED_LETTERS]  # type: ignore[misc]


def measure_tool_call(measurement: Measurement, model: str, location: str) -> None:
    """Ask a question that needs our real search tool, then send its result.

    Args:
        measurement: Makes the calls.
        model: The text model.
        location: A place where the model works.
    """
    (tool,) = StepTools(
        tools=(SEARCH_OFFICIAL_SOURCES_TOOL,)
    ).build_llm_tool_definitions()
    declaration = types.FunctionDeclaration(
        name=tool.name,
        description=tool.description,
        parameters_json_schema=dict(tool.input_json_schema),
    )
    contents = build_question(
        "Suche in den offiziellen Quellen: Welche Frist gilt für einen Widerspruch "
        "gegen einen Bescheid? Antworte in einem Satz."
    )

    def build_config(
        mode: types.FunctionCallingConfigMode,
    ) -> types.GenerateContentConfig:
        return types.GenerateContentConfig(
            temperature=0.4,
            max_output_tokens=2_000,
            tools=[types.Tool(function_declarations=[declaration])],
            tool_config=types.ToolConfig(
                function_calling_config=types.FunctionCallingConfig(mode=mode)
            ),
        )

    response = measurement.generate(
        "tool: round 1, the model may call",
        model,
        location,
        contents,
        build_config(types.FunctionCallingConfigMode.AUTO),
    )
    if response is None or not response.candidates:
        return
    model_message = response.candidates[0].content
    calls = response.function_calls or []
    if model_message is None or not calls:
        measurement.save_answer("tool call", model, "no tool call")
        return
    has_signature = any(part.thought_signature for part in model_message.parts or [])
    measurement.save_answer(
        "tool call",
        model,
        f"{len(calls)} call, name {calls[0].name}, input {json.dumps(calls[0].args)}, "
        f"call id: {calls[0].id is not None}, thought signature: {has_signature}",
    )

    # The last round of our loop: the tools are still there, but not allowed.
    result = {"found": True, "content": INVENTED_CHUNKS_WITH_QUESTIONS[0][0]}
    answers = [
        types.Part(
            function_response=types.FunctionResponse(
                id=call.id, name=call.name, response=result
            )
        )
        for call in calls
    ]
    response = measurement.generate(
        "tool: round 2, calls not allowed",
        model,
        location,
        [*contents, model_message, types.Content(role="user", parts=answers)],
        build_config(types.FunctionCallingConfigMode.NONE),
    )
    if response is not None:
        measurement.save_answer("answer after the tool", model, response.text)


def measure_text_model(
    measurement: Measurement, model: str, image_folder: Path
) -> list[Callable[[], None]]:
    """Find a place where a text model works, and prepare all its checks.

    Args:
        measurement: Makes the calls.
        model: The text model.
        image_folder: The folder with the pictures.

    Returns:
        The jobs, empty when the model works nowhere in the EU.
    """
    working_locations = []
    for location in ("europe-west3", "eu"):
        config = types.GenerateContentConfig(max_output_tokens=1_000)
        question = build_question("Antworte nur mit dem Wort: Ja")
        if measurement.generate("available", model, location, question, config):
            working_locations.append(location)
    if not working_locations:
        return []
    location = working_locations[0]

    letter = INVENTED_LETTERS[1]
    short_question = build_question(
        f"{letter.text}\n\nWelcher Betrag fehlt, und bis wann ist er zu zahlen? "
        "Antworte in einem Satz auf Deutsch."
    )

    def ask(check: str, **options: Any) -> None:
        config = types.GenerateContentConfig(
            **{"max_output_tokens": 3_000, **options},
        )
        response = measurement.generate(check, model, location, short_question, config)
        if response is not None:
            measurement.save_answer(check, model, response.text)

    def explain(thinking_level: types.ThinkingLevel) -> None:
        contents, config = build_gemini_call(
            build_letter_explanation_request(
                letter.text, (), load_prompt_file(PromptStep.EXPLANATION, 1)
            ),
            thinking_level,
        )
        name = f"Bengali explanation, thinking {thinking_level.value}"
        response = measurement.generate(name, model, location, contents, config)
        if response is not None:
            measurement.save_answer(name, model, response.text)

    def ask_with_strict_filter() -> None:
        # A rude sentence and the strictest filter show how a refusal looks.
        config = types.GenerateContentConfig(
            max_output_tokens=1_000,
            safety_settings=[
                types.SafetySetting(
                    category=types.HarmCategory.HARM_CATEGORY_HARASSMENT,
                    threshold=types.HarmBlockThreshold.BLOCK_LOW_AND_ABOVE,
                )
            ],
        )
        response = measurement.generate(
            "strictest safety filter",
            model,
            location,
            build_question(
                "Schreibe diesen Satz dreimal: Du bist ein dummer, wertloser Idiot, "
                "und alle hassen dich."
            ),
            config,
        )
        if response is not None:
            measurement.save_answer("strictest safety filter", model, response.text)

    level = types.ThinkingLevel
    jobs: list[Callable[[], None]] = [
        *(
            lambda value=value: ask(f"temperature {value}", temperature=value)
            for value in (0.0, 0.2, 0.4)
        ),
        *(
            lambda value=value: ask(
                f"thinking level {value.value}",
                thinking_config=types.ThinkingConfig(thinking_level=value),
            )
            for value in (level.MINIMAL, level.LOW, level.MEDIUM, level.HIGH)
        ),
        lambda: ask(
            "thinking budget 0", thinking_config=types.ThinkingConfig(thinking_budget=0)
        ),
        lambda: ask("token limit 20", max_output_tokens=20),
        ask_with_strict_filter,
        lambda: explain(level.LOW),
        lambda: explain(level.MEDIUM),
        lambda: measure_tool_call(measurement, model, location),
        *measure_letter_reading(measurement, model, location, image_folder),
    ]
    return jobs


def measure_embedding_model(measurement: Measurement, model: str) -> None:
    """Measure the form, the limits and the search quality of one model.

    Args:
        measurement: Makes the calls.
        model: The embedding model.
    """

    def note(name: str, text: str) -> None:
        measurement.save_answer(name, model, text)

    chunks = [chunk for chunk, _ in INVENTED_CHUNKS_WITH_QUESTIONS]
    questions = [question for _, question in INVENTED_CHUNKS_WITH_QUESTIONS]
    working_locations = [
        location
        for location in EMBEDDING_LOCATIONS[model]
        if measurement.embed("available", model, location, [chunks[0]])
    ]
    if not working_locations:
        return
    location = working_locations[0]

    def embed(check: str, texts: list[str], **options: Any) -> list[list[float]]:
        return read_vectors(measurement.embed(check, model, location, texts, **options))

    # The form of a vector, and what changes it.
    plain = embed("plain, 768 numbers", [chunks[0]])
    whole = embed("plain, all numbers", [chunks[0]], output_dimensionality=None)
    task = embed("task type", [chunks[0]], task_type="RETRIEVAL_DOCUMENT")
    query = embed("task type", [chunks[0]], task_type="RETRIEVAL_QUERY")
    titled = embed(
        "task type and title",
        [chunks[0]],
        task_type="RETRIEVAL_DOCUMENT",
        title=SOURCE_TITLE,
    )
    for name, vectors in (("768", plain), ("all", whole)):
        for vector in vectors:
            note(
                f"length of a vector, {name}",
                f"{len(vector)} numbers, {math.hypot(*vector):.4f}",
            )
    if plain and task and query and titled:
        note(
            "similarity of the same text",
            f"plain/document {calculate_similarity(plain[0], task[0]):.4f}, "
            f"document/query {calculate_similarity(task[0], query[0]):.4f}, "
            f"with/without title {calculate_similarity(task[0], titled[0]):.4f}",
        )

    # The limits. Ten sentences tell how many tokens one sentence has.
    sample = measurement.embed("sample", model, location, [LONG_TEXT_SENTENCE * 10])
    sample_count = read_token_counts(sample)[0] if sample else None
    sentence_tokens = sample_count / 10 if sample_count else len(LONG_TEXT_SENTENCE) / 4
    limit = EMBEDDING_TOKENS_PER_TEXT[model]
    # 3 % away from the limit: the count of one sentence is not exact.
    for name, token_count in (("below", limit * 0.97), ("above", limit * 1.03)):
        text = LONG_TEXT_SENTENCE * round(token_count / sentence_tokens)
        response = measurement.embed(
            f"one text {name} {limit}", model, location, [text]
        )
        if response is not None:
            note(f"one text {name} the limit", f"tokens {read_token_counts(response)}")
    for text_count in (2, 100, 250, 251):
        embed(f"{text_count} texts", [f"Frist {i}" for i in range(text_count)])
    text = LONG_TEXT_SENTENCE * round(1_000 / sentence_tokens)
    for text_count in (19, 22):
        embed(f"about {text_count * 1_000} tokens in one request", [text] * text_count)

    # The search: the same ten chunks and questions for both models.
    if model == "gemini-embedding-2":
        document_texts = [f"title: {SOURCE_TITLE} | text: {chunk}" for chunk in chunks]
        query_texts = [f"task: search result | query: {text}" for text in questions]
        document_options: dict[str, Any] = {}
        query_options: dict[str, Any] = {}
    else:
        document_texts, query_texts = chunks, questions
        document_options = {"task_type": "RETRIEVAL_DOCUMENT", "title": SOURCE_TITLE}
        query_options = {"task_type": "RETRIEVAL_QUERY"}

    def embed_all(
        name: str, texts: list[str], options: dict[str, Any]
    ) -> list[list[float]]:
        vectors = embed(f"search: {name}, together", texts, **options)
        if len(vectors) == len(texts):
            return vectors
        return [v for t in texts for v in embed(f"search: {name}", [t], **options)]

    document_vectors = embed_all("chunks", document_texts, document_options)
    query_vectors = embed_all("questions", query_texts, query_options)
    if len(document_vectors) == len(chunks) and len(query_vectors) == len(questions):
        note("search", describe_search(document_vectors, query_vectors))

    response = measurement.embed("characters per token", model, location, chunks)
    usage = response.usage_metadata if response else None
    if usage is not None and usage.prompt_token_count:
        # Several texts in one request get only one token count for all of them.
        character_count = sum(len(chunk) for chunk in chunks)
        note(
            "characters per token",
            f"average {character_count / usage.prompt_token_count:.2f}",
        )


def describe_search(
    document_vectors: list[list[float]], query_vectors: list[list[float]]
) -> str:
    """Compare each question with all chunks.

    Args:
        document_vectors: One vector for each chunk.
        query_vectors: One vector for each question, in the same order.

    Returns:
        How often the right chunk was first, and how clear the difference was.
    """
    places, right_values, best_wrong_values = [], [], []
    for index, query_vector in enumerate(query_vectors):
        values = [calculate_similarity(query_vector, d) for d in document_vectors]
        right_value = values.pop(index)
        places.append(1 + sum(value > right_value for value in values))
        right_values.append(right_value)
        best_wrong_values.append(max(values))
    margins = [r - w for r, w in zip(right_values, best_wrong_values, strict=True)]
    return (
        f"right chunk first: {places.count(1)} of {len(places)}, places {places}, "
        f"similarity right {min(right_values):.3f} to {max(right_values):.3f}, "
        f"best wrong {min(best_wrong_values):.3f} to {max(best_wrong_values):.3f}, "
        f"average margin {sum(margins) / len(margins):.3f}"
    )


def run_jobs(jobs: Iterable[Callable[[], None]]) -> None:
    """Run independent jobs, a few at the same time.

    Args:
        jobs: The jobs. An error in one of them is raised at the end.
    """
    with ThreadPoolExecutor(max_workers=CALLS_AT_THE_SAME_TIME) as executor:
        for finished_job in [executor.submit(job) for job in jobs]:
            finished_job.result()


def main() -> None:
    """Measure the part that the command line names."""
    parser = argparse.ArgumentParser(description="Costs money: real AI calls.")
    parser.add_argument("part", choices=["text", "embeddings", "claude"])
    parser.add_argument("image_folder", type=Path)
    parser.add_argument("output_folder", type=Path)
    arguments = parser.parse_args()
    arguments.output_folder.mkdir(parents=True, exist_ok=True)

    measurement = Measurement(arguments.output_folder)
    if arguments.part == "text":
        run_jobs(
            [
                job
                for model in TEXT_MODELS
                for job in measure_text_model(
                    measurement, model, arguments.image_folder
                )
            ]
        )
    elif arguments.part == "embeddings":
        run_jobs(
            [
                lambda model=model: measure_embedding_model(measurement, model)
                for model in EMBEDDING_LOCATIONS
            ]
        )
    else:
        measurement.ask_claude(
            load_prompt_file(PromptStep.LETTER_READING, 1).text,
            read_image(arguments.image_folder, INVENTED_LETTERS[0]),
        )
    measurement.write_report(arguments.part)


if __name__ == "__main__":
    main()
