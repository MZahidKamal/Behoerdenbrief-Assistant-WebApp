"""Send one invented letter through all AI steps with the real models (T-149).

EVERY RUN COSTS MONEY. It refuses to run in CI. It stops before call 60 and
before the estimated cost reaches 0.90 EUR, counted over all runs that use the
same output folder.

It uses the providers, requests and checks of the app, never the package of
Google itself. It runs inside the server container, because only there the
settings exist. The folder holds the pages of one letter, in the order of the
file names, as `.jpg` or `.png`:

    docker compose cp server_side/scripts/smoke_test_ai_models.py server:/tmp/
    docker compose cp <folder with the pages> server:/tmp/pages
    docker compose exec -T -e PYTHONPATH=/app -e GOOGLE_CLOUD_LOCATION=eu server \
        python /tmp/smoke_test_ai_models.py /tmp/pages /tmp/smoke --with-search

Only for invented letters: the answers are written into the output folder. No
setting and no text of a provider error is ever printed.
"""

import argparse
import asyncio
import dataclasses
import json
import math
import os
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Final
from uuid import UUID

from app.core.config import Settings, load_settings
from app.core.logging import configure_logging
from app.features.authorities.tools import (
    LIST_AUTHORITIES_TOOL,
    ListAuthoritiesToolOutput,
    ListedAuthority,
)
from app.features.knowledge.embedding import embed_chunks, embed_queries
from app.features.knowledge.text_chunking import TextChunk, estimate_token_count
from app.features.letters.authority_recognition import (
    build_authority_recognition_request,
    read_authority_answer,
)
from app.features.letters.explanation_block import build_explanation_block
from app.features.letters.letter_explanation import (
    build_letter_explanation_request,
    read_explanation_answer,
)
from app.features.letters.letter_reading import (
    build_letter_reading_request,
    read_letter_answer,
)
from app.features.letters.letter_translation import (
    build_letter_translation_request,
    read_translation_answer,
)
from app.features.letters.schemas import LetterExplanationResult, LetterReadingResult
from app.features.replies.german_letter import (
    build_german_letter_request,
    read_german_letter_answer,
)
from app.features.replies.reply_preview import (
    build_reply_preview_request,
    read_reply_preview_answer,
)
from app.integrations.embeddings.model import build_embedding_model
from app.integrations.google_cloud import close_google_cloud_clients
from app.integrations.llm.base import (
    LlmAssistantMessage,
    LlmImagePart,
    LlmImageType,
    LlmMessage,
    LlmRequest,
    LlmResult,
    LlmTextPart,
    LlmToolResult,
    LlmToolResultsMessage,
    LlmUserMessage,
)
from app.integrations.llm.client import build_llm_client
from app.integrations.llm.prompt_building import build_tool_result_text
from app.integrations.llm.prompt_files import PromptFile, PromptStep, load_prompt_file
from app.tool_registry import tool_registry

MAX_CALLS: Final = 60
MAX_COST_IN_EUR: Final = 0.90

TEXT_MODEL: Final = "gemini-3.8-flash"
EMBEDDING_MODEL: Final = "gemini-embedding-001"
# USD for one million tokens in the EU, read on 2026-12-27 (MEMORY D-339). One
# USD counts as one EUR, so the estimate is too high.
INPUT_PRICE: Final = 1.65
OUTPUT_PRICE: Final = 8.25
EMBEDDING_PRICE: Final = 0.17
# Measured: 1,092 tokens for a page image.
TOKENS_OF_A_PAGE: Final = 1_200

AUTHORITY_NAME: Final = "Beispiel-Krankenkasse"
# The first one has written the invented letters of this script.
INVENTED_AUTHORITIES: Final = tuple(
    ListedAuthority(
        id=UUID(int=number, version=4),
        display_name=display_name,
        alternative_names=(),
        description=description,
    )
    for number, (display_name, description) in enumerate(
        (
            (AUTHORITY_NAME, "Gesetzliche Krankenversicherung"),
            ("Jobcenter Musterstadt", "Bürgergeld"),
            ("Familienkasse Musterland", "Kindergeld und Kinderzuschlag"),
        ),
        start=1,
    )
)
SOURCE_TITLE: Final = "Merkblatt Leistungen für Familien und Arbeitsuchende"
# Pairs of a chunk and a question in other words. The topics are close to each
# other on purpose, so a weak model finds the wrong one.
CHUNKS_WITH_QUESTIONS: Final = (
    (
        "Ratenzahlung und Stundung. Kann eine Forderung nicht auf einmal beglichen "
        "werden, ist auf Antrag eine Stundung oder Zahlung in Teilbeträgen möglich, "
        "wenn die sofortige Einziehung eine erhebliche Härte wäre.",
        "Ich kann die Rückforderung nicht sofort bezahlen. Was kann ich tun?",
    ),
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
)


class CallLog:
    """Counts calls and money, stops before the limits, and keeps the answers."""

    def __init__(
        self,
        output_folder: Path,
        *,
        call_limit: int = MAX_CALLS,
        cost_limit: float = MAX_COST_IN_EUR,
    ) -> None:
        self._call_limit = call_limit
        self._cost_limit = cost_limit
        self._output_folder = output_folder
        self._state_file = output_folder / "budget.json"
        self._reserved_cost = 0.0
        self.call_count = 0
        self.cost = 0.0
        self.rows: list[dict[str, object]] = []
        self.answers: dict[str, object] = {}
        if self._state_file.exists():
            state = json.loads(self._state_file.read_text(encoding="utf-8"))
            self.call_count = int(state["call_count"])
            self.cost = float(state["cost"])

    async def run[ResultType](
        self,
        name: str,
        send: Callable[[], Awaitable[ResultType]],
        *,
        highest_cost: float,
        read_cost: Callable[[ResultType], float],
        possible_calls: int = 1,
    ) -> ResultType:
        """Make one call and write its row of the table.

        Args:
            name: The step, for the table.
            send: Makes the call.
            highest_cost: What the call can cost at most, in EUR.
            read_cost: Calculates the real cost from the answer.
            possible_calls: How many calls our own code can make for it.

        Returns:
            The answer.

        Raises:
            SystemExit: The call could go over a limit. It was not sent.
        """
        spent_cost = self.cost + self._reserved_cost
        if (
            self.call_count + possible_calls > self._call_limit
            or spent_cost + highest_cost > self._cost_limit
        ):
            raise SystemExit(f"Not sent, limit of calls or cost: {name}.")
        self.call_count += possible_calls
        self._reserved_cost += highest_cost
        self._save_state()

        row: dict[str, object] = {"step": name}
        self.rows.append(row)
        # An unknown end, for example a time limit, counts with its worst case.
        real_cost = highest_cost
        start_time = time.monotonic()
        try:
            result = await send()
            real_cost = read_cost(result)
        except Exception as error:
            # The errors of our providers hold no text of the provider.
            row["check"] = f"{type(error).__name__}: {error}"
            raise
        finally:
            row["seconds"] = round(time.monotonic() - start_time, 1)
            self._reserved_cost -= highest_cost
            self.cost += real_cost
            self._save_state()
        return result

    def add_check(self, name: str, check: str, answer: object) -> None:
        """Write what our own check says about an answer, and keep the answer.

        Args:
            name: The step.
            check: The short result for the table.
            answer: The whole answer, for a person to read.
        """
        for row in self.rows:
            if row["step"] == name:
                row["check"] = check
        self.answers[name] = answer

    def write_report(self) -> None:
        """Print the table, and write it and the answers into the folder."""
        columns = ("step", "seconds", "input", "output", "end", "check")
        lines = [f"| {' | '.join(columns)} |", "|" + "---|" * len(columns)]
        for row in self.rows:
            cells = (str(row.get(column, "")) for column in columns)
            lines.append(f"| {' | '.join(cells)} |")
        lines.append(
            f"\nAll runs: {self.call_count} calls, estimated {self.cost:.4f} EUR."
        )
        table = "\n".join(lines)
        print(table)
        (self._output_folder / "table.md").write_text(table, encoding="utf-8")
        (self._output_folder / "answers.json").write_text(
            json.dumps(self.answers, ensure_ascii=False, indent=1, default=str),
            encoding="utf-8",
        )

    def _save_state(self) -> None:
        # An open call counts with its worst case, also when the script breaks.
        state = {
            "call_count": self.call_count,
            "cost": self.cost + self._reserved_cost,
        }
        self._state_file.write_text(json.dumps(state), encoding="utf-8")


def load_active_prompt_file(settings: Settings, step: PromptStep) -> PromptFile:
    """Load the prompt that the app uses for a step.

    Args:
        settings: The settings, which choose the version of each step.
        step: The step.

    Returns:
        The prompt file of the active version.
    """
    version_number: int = getattr(settings, f"prompt_version_{step.value}")
    return load_prompt_file(step, version_number)


class SmokeTest:
    """Sends the letter through the steps of the app, one after the other."""

    def __init__(self, settings: Settings, call_log: CallLog) -> None:
        self._settings = settings
        self._llm_client = build_llm_client(settings)
        self._embedding_model = build_embedding_model(settings)
        self._call_log = call_log

    async def ask(self, name: str, step: PromptStep, request: LlmRequest) -> LlmResult:
        """Send the request of a step.

        Args:
            name: The name for the table.
            step: The step, which chooses the model.
            request: The request that the app would send.

        Returns:
            The answer, not checked yet.
        """

        async def send() -> LlmResult:
            # One call and no second try: the money is reserved for one.
            return await self._llm_client.send_single_request(step, request)

        result = await self._call_log.run(
            name,
            send,
            highest_cost=estimate_highest_cost(request),
            read_cost=read_cost,
        )
        counts_mark = "" if result.token_counts_complete else " (not complete)"
        self._call_log.rows[-1] |= {
            "input": f"{result.input_tokens}{counts_mark}",
            "output": result.output_tokens,
            "end": result.end_reason.value,
        }
        # The raw answer first: a check can refuse it.
        self._call_log.add_check(name, "refused by our check", result.text)
        return result

    async def read_letter(self, pages: list[LlmImagePart]) -> LetterReadingResult:
        """Read the pages, as the first step of the app does.

        Args:
            pages: The images in the order of the pages.

        Returns:
            The checked text and header.
        """
        name = f"letter reading, {len(pages)} pages"
        request = build_letter_reading_request(
            pages, load_active_prompt_file(self._settings, PromptStep.LETTER_READING)
        )
        result = read_letter_answer(
            await self.ask(name, PromptStep.LETTER_READING, request)
        )
        header = result.header
        self._call_log.add_check(
            name,
            f"ok, {len(result.extracted_text)} characters, deadlines "
            f"{[str(deadline.date) for deadline in header.deadlines]}, "
            f"{len(header.reference_numbers)} reference numbers, dropped "
            f"{result.dropped_deadline_count}+{result.dropped_reference_number_count}",
            result.model_dump(mode="json"),
        )
        return result

    async def translate(self, letter_text: str) -> None:
        """Translate the letter.

        Args:
            letter_text: The text of the letter reading.
        """
        name = "translation"
        request = build_letter_translation_request(
            letter_text, load_active_prompt_file(self._settings, PromptStep.TRANSLATION)
        )
        result = read_translation_answer(
            await self.ask(name, PromptStep.TRANSLATION, request), letter_text
        )
        self._call_log.add_check(
            name,
            f"ok, {len(result.paragraphs)} paragraphs",
            [
                "".join(segment.text for segment in paragraph.segments)
                for paragraph in result.paragraphs
            ],
        )

    async def explain(self, letter: LetterReadingResult) -> LetterExplanationResult:
        """Explain the letter, without chunks of official sources.

        Args:
            letter: The result of the letter reading.

        Returns:
            The checked explanation.
        """
        name = "explanation"
        request = build_letter_explanation_request(
            letter.extracted_text,
            (),
            load_active_prompt_file(self._settings, PromptStep.EXPLANATION),
        )
        result = read_explanation_answer(
            await self.ask(name, PromptStep.EXPLANATION, request),
            letter.extracted_text,
            letter.header.letter_date,
            (),
        )
        self._call_log.add_check(
            name,
            f"ok, deadline {result.deadline.date if result.deadline else None}, "
            f"reply needed {result.reply_needed}, {result.confidence_level.value}",
            result.model_dump(mode="json"),
        )
        return result

    async def write_reply(
        self, letter: LetterReadingResult, explanation: LetterExplanationResult
    ) -> None:
        """Write the Bengali preview and then the German letter.

        Args:
            letter: The result of the letter reading.
            explanation: The checked explanation.
        """
        name = "reply preview"
        deadline = explanation.deadline
        request = build_reply_preview_request(
            letter.extracted_text,
            build_explanation_block(
                summary=explanation.summary,
                required_actions=explanation.required_actions,
                effective_deadline=deadline.date if deadline else None,
                reply_needed_reason=explanation.reply_needed_reason,
                uncertainty_note=explanation.uncertainty_note,
            ),
            (),
            load_active_prompt_file(self._settings, PromptStep.REPLY_PREVIEW),
        )
        preview = read_reply_preview_answer(
            await self.ask(name, PromptStep.REPLY_PREVIEW, request)
        )
        self._call_log.add_check(
            name,
            f"ok, {len(preview.open_questions)} open questions",
            preview.model_dump(mode="json"),
        )

        name = "German letter"
        request = build_german_letter_request(
            letter_text=letter.extracted_text,
            knowledge_blocks=(),
            reply_preview=preview.preview_text,
            open_questions=preview.open_questions,
            prompt_file=load_active_prompt_file(
                self._settings, PromptStep.GERMAN_LETTER
            ),
        )
        german_letter = read_german_letter_answer(
            await self.ask(name, PromptStep.GERMAN_LETTER, request),
            reply_preview=preview.preview_text,
            letter_text=letter.extracted_text,
            reference_numbers=[
                number.value for number in letter.header.reference_numbers
            ],
        )
        self._call_log.add_check(
            name,
            f"ok, {len(german_letter.body_paragraphs)} paragraphs",
            german_letter.model_dump(mode="json"),
        )

    async def recognise_authority(self, letter: LetterReadingResult) -> None:
        """Ask who wrote the letter. The model must call a tool for it.

        Args:
            letter: The result of the letter reading.
        """
        step = PromptStep.AUTHORITY_RECOGNITION
        request = build_authority_recognition_request(
            letter.extracted_text,
            letter.header.sender.address,
            tool_registry.get_step_tools(step).build_llm_tool_definitions(),
            load_active_prompt_file(self._settings, step),
        )
        name = "authority recognition, round 1"
        first_result = await self.ask(name, step, request)
        tool_calls = first_result.tool_calls
        called_names = [call.tool_name for call in tool_calls]
        if called_names != [LIST_AUTHORITIES_TOOL.name]:
            self._call_log.add_check(name, f"other calls: {called_names}", None)
            return
        has_signature = tool_calls[0].provider_signature is not None
        self._call_log.add_check(
            name, f"ok, {called_names}, signature: {has_signature}", None
        )

        # The tool itself needs the database, so its result is invented.
        result_text = build_tool_result_text(
            ListAuthoritiesToolOutput(authorities=INVENTED_AUTHORITIES).model_dump(
                mode="json"
            )
        )
        second_request = dataclasses.replace(
            request,
            messages=(
                *request.messages,
                LlmAssistantMessage(text=first_result.text, tool_calls=tool_calls),
                LlmToolResultsMessage(
                    tool_results=(
                        LlmToolResult(
                            call_id=tool_calls[0].call_id,
                            tool_name=tool_calls[0].tool_name,
                            content=result_text,
                            is_error=False,
                        ),
                    )
                ),
            ),
            tool_calls_allowed=False,
        )
        name = "authority recognition, round 2, no calls allowed"
        answer = read_authority_answer(
            await self.ask(name, step, second_request),
            [authority.id for authority in INVENTED_AUTHORITIES],
        )
        is_right = answer.authority_id == INVENTED_AUTHORITIES[0].id
        self._call_log.add_check(
            name,
            f"ok, right authority: {is_right}, {answer.confidence_level.value}",
            answer.model_dump(mode="json"),
        )

    async def search(self) -> None:
        """Embed ten chunks and ten questions, and look for the right chunk."""
        chunks = [
            TextChunk(
                content=content,
                section_title=None,
                page_number=None,
                token_count=estimate_token_count(content),
                repeated_character_count=0,
            )
            for content, _ in CHUNKS_WITH_QUESTIONS
        ]
        questions = [question for _, question in CHUNKS_WITH_QUESTIONS]
        provider = self._embedding_model.provider
        vectors = []
        for name, send in (
            (
                "embedding, 10 chunks",
                lambda: embed_chunks(
                    provider,
                    EMBEDDING_MODEL,
                    chunks,
                    authority_name=AUTHORITY_NAME,
                    source_title=SOURCE_TITLE,
                ),
            ),
            (
                "embedding, 10 questions",
                lambda: embed_queries(provider, EMBEDDING_MODEL, questions),
            ),
            (
                "embedding, 1 question",
                lambda: embed_queries(provider, EMBEDDING_MODEL, questions[:1]),
            ),
        ):
            result = await self._call_log.run(
                name,
                send,
                highest_cost=0.001,
                read_cost=lambda texts: texts.input_tokens * EMBEDDING_PRICE / 1e6,
                # Our code tries once more after a temporary error.
                possible_calls=2,
            )
            self._call_log.rows[-1]["input"] = result.input_tokens
            lengths = [math.hypot(*vector) for vector in result.vectors]
            self._call_log.add_check(
                name,
                f"ok, {len(result.vectors)} vectors, lengths "
                f"{min(lengths):.6f} to {max(lengths):.6f}",
                None,
            )
            vectors.append(result.vectors)

        chunk_vectors, question_vectors, _ = vectors
        right_count = sum(
            max(
                range(len(chunk_vectors)),
                key=lambda place: math.sumprod(chunk_vectors[place], question_vector),
            )
            == index
            for index, question_vector in enumerate(question_vectors)
        )
        self._call_log.rows.append(
            {
                "step": "search",
                "check": f"right chunk first: {right_count} of {len(questions)}",
            }
        )


def estimate_highest_cost(request: LlmRequest) -> float:
    """Work out what one call can cost at most.

    Args:
        request: The request before it is sent.

    Returns:
        The cost in EUR when the answer is as long as it may be.
    """
    input_tokens = len(request.system_prompt) / 2 + sum(
        map(_count_highest_tokens, request.messages)
    )
    # 5,000 more for the schema and the tools.
    return _calculate_cost(input_tokens + 5_000, request.max_output_tokens)


def _count_highest_tokens(message: LlmMessage) -> int:
    # One token for each character is the most that Bengali needs.
    if isinstance(message, LlmUserMessage):
        return sum(
            len(part.text) if isinstance(part, LlmTextPart) else TOKENS_OF_A_PAGE
            for part in message.parts
        )
    if isinstance(message, LlmToolResultsMessage):
        return sum(len(result.content) for result in message.tool_results)
    return len(message.text) + sum(
        len(json.dumps(dict(call.tool_input), ensure_ascii=False))
        for call in message.tool_calls
    )


def read_cost(result: LlmResult) -> float:
    """Work out what a finished call has cost.

    Args:
        result: The answer with its token counts.

    Returns:
        The cost in EUR.
    """
    return _calculate_cost(result.input_tokens, result.output_tokens)


def load_settings_for_real_models(timeout_seconds: int) -> Settings:
    """Load the settings and choose the real provider, for this script only.

    `.env` stays as it is.

    Args:
        timeout_seconds: The time limit of one call.

    Returns:
        The changed copy of the settings.
    """
    return load_settings(environment_file=None).model_copy(
        update={
            "llm_provider": "vertex_gemini",
            "llm_model_vision": TEXT_MODEL,
            "llm_model_text": TEXT_MODEL,
            "llm_timeout_seconds": timeout_seconds,
            "embedding_model": EMBEDDING_MODEL,
        }
    )


def _calculate_cost(input_tokens: float, output_tokens: float) -> float:
    return (input_tokens * INPUT_PRICE + output_tokens * OUTPUT_PRICE) / 1e6


def _read_pages(page_folder: Path) -> list[LlmImagePart]:
    image_types = {".jpg": LlmImageType.JPEG, ".png": LlmImageType.PNG}
    return [
        LlmImagePart(
            image_type=image_types[file.suffix], image_content=file.read_bytes()
        )
        for file in sorted(page_folder.iterdir())
        if file.suffix in image_types
    ]


async def run_smoke_test(arguments: argparse.Namespace) -> None:
    """Send the letter through all steps and write the report.

    Args:
        arguments: The arguments of the command line.
    """
    settings = load_settings_for_real_models(arguments.timeout_seconds)
    configure_logging(settings)
    call_log = CallLog(arguments.output_folder)
    smoke_test = SmokeTest(settings, call_log)
    try:
        letter = await smoke_test.read_letter(_read_pages(arguments.page_folder))
        await smoke_test.translate(letter.extracted_text)
        explanation = await smoke_test.explain(letter)
        await smoke_test.write_reply(letter, explanation)
        await smoke_test.recognise_authority(letter)
        if arguments.with_search:
            await smoke_test.search()
    finally:
        await close_google_cloud_clients()
        call_log.write_report()


def main() -> None:
    """Read the command line and run the test, but never in CI.

    Raises:
        SystemExit: The variable `CI` is set.
    """
    if os.environ.get("CI"):
        raise SystemExit("This script costs money. It does not run in CI.")

    parser = argparse.ArgumentParser(description="Costs money: real AI calls.")
    parser.add_argument("page_folder", type=Path)
    parser.add_argument("output_folder", type=Path)
    parser.add_argument("--with-search", action="store_true")
    # Higher than in the app, so a slow step shows its real time.
    parser.add_argument("--timeout-seconds", type=int, default=300)
    arguments = parser.parse_args()
    arguments.output_folder.mkdir(parents=True, exist_ok=True)
    asyncio.run(run_smoke_test(arguments))


if __name__ == "__main__":
    main()
