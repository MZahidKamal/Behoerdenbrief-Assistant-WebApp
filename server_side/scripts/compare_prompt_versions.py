"""Compare two versions of the prompts with the real model (T-465, RAG §7.1).

EVERY RUN COSTS MONEY. It refuses to run in CI. It stops before call 300 and
before the estimated cost reaches 1.70 EUR, counted over all runs that use the
same output folder.

It sends invented letters through the steps of the app and counts the errors
that a program can count. A person reads the kept answers for the rest. It
stands in for the evaluation of RAG §11 until T-354 has built that.

It runs inside the server container, like `smoke_test_ai_models.py`:

    docker compose exec -T server mkdir -p /tmp/comparison
    docker compose cp server_side/scripts server:/tmp/comparison/
    docker compose exec -T -e PYTHONPATH=/tmp/comparison:/app \
        -e GOOGLE_CLOUD_LOCATION=eu server \
        python -m scripts.compare_prompt_versions /tmp/comparison/runs \
        --label first --versions 1 2 --groups 1 --runs 3

Known limits: a pattern can count a right sentence as an error and can miss a
wrong one. The same patterns count for both versions.
"""

import argparse
import asyncio
import dataclasses
import json
import os
import re
import unicodedata
from collections import Counter
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Final

from pydantic import BaseModel

from app.core.logging import configure_logging
from app.features.letters.explanation_block import build_explanation_block
from app.features.letters.letter_explanation import (
    build_letter_explanation_request,
    read_explanation_answer,
)
from app.features.letters.letter_translation import (
    build_letter_translation_request,
    read_translation_answer,
)
from app.features.letters.schemas import LetterExplanationResult
from app.features.replies.attachment_claims import (
    SENTENCE_END_AFTER_WORD,
    count_preview_attachments,
)
from app.features.replies.german_letter import (
    build_german_letter_request,
    read_german_letter_answer,
)
from app.features.replies.reply_preview import (
    build_reply_preview_request,
    read_reply_preview_answer,
)
from app.features.replies.schemas import GermanLetterResult, ReplyPreviewResult
from app.integrations.google_cloud import close_google_cloud_clients
from app.integrations.llm.answers import LlmAnswerInvalidError
from app.integrations.llm.base import LlmProviderError, LlmRequest, LlmResult
from app.integrations.llm.client import LlmClient, build_llm_client
from app.integrations.llm.prompt_files import PromptStep, load_prompt_file
from scripts.prompt_comparison_cases import LETTER_CASES, AnsweredReply, LetterCase
from scripts.smoke_test_ai_models import (
    CallLog,
    estimate_highest_cost,
    load_settings_for_real_models,
    read_cost,
)

COMPARISON_MAX_CALLS: Final = 300
COMPARISON_MAX_COST_IN_EUR: Final = 1.70
LETTER_FOLDER: Final = Path(__file__).parent / "prompt_comparison_letters"
DEFAULT_PARALLEL_CHAINS: Final = 8
# Less than in the app: an open call reserves the cost of all these tokens. The
# translation of the ten pages needed 6,370.
TRANSLATION_MAX_OUTPUT_TOKENS: Final = 8_000
# "chain" is explanation, preview and German letter; "answered" is the letter
# after the answers of the user.
STEP_CHOICES: Final = ("translation", "chain", "answered")

PRINTED_DATE: Final = re.compile(r"[0-9]{1,2}\.[0-9]{1,2}\.[0-9]{4}")
# "before this date" and "in time", in a sentence without a date.
VAGUE_TIME: Final = (
    "(?:এই|এ|সেই|উক্ত) (?:তারিখ|দিন|সময়)|(?:নির্দিষ্ট|নির্ধারিত) (?:সময়|তারিখ)"
    "|সময়মতো|সময়মত |যথাসময়ে"
)
IMMEDIATELY: Final = "অবিলম্বে|দ্রুত|তাড়াতাড়ি|এখনই"
INVENTED_ACCOUNT: Final = (
    r"(?:উল্লেখিত|উল্লিখিত|দেওয়া|দেয়া|প্রদত্ত)\s+(?:\S+\s+){0,2}(?:অ্যাকাউন্ট|একাউন্ট)"
)
ALWAYS_WRONG_WORDS: Final = r"অবদান|চাঁদা|তাকিদ|তাগাদা|প্রশংসাপত্র|পরিচর্যা\s+বীমা"
# "কিস্তি" for a Beitrag. In a reply about paying in parts it can be right.
WRONG_WORDS: Final = (
    f"{ALWAYS_WRONG_WORDS}"
    r"|(?:বকেয়া|মাসের|বীমার|মাসিক)\s+কিস্তি|কিস্তি\s+বকেয়া"
)
WRONG_PAGE_ORDER: Final = r"পৃষ্ঠা\s*[0-9]+\s*(?:এর|-এর|/)\s*[0-9]+"
# The user has done or decided something, although he has said nothing yet.
CLAIM_IN_PREVIEW: Final = (
    "পাঠাচ্ছি|পাঠালাম|পাঠিয়েছি|পাঠাব|জমা দিচ্ছি|জমা দেব|দাখিল করছি|প্রদান করছি"
    "|সংযুক্ত (?:করছি|করেছি|করলাম|করা হলো|করা হয়েছে)|যুক্ত করছি|পূরণ কর(?:েছি|ছি)"
    "|স্বাক্ষর কর(?:েছি|ছি)|আবেদন (?:করছি|জানাচ্ছি)|পরিশোধ কর(?:ব|বো|ছি|েছি)"
    "|করতে চাই|সিদ্ধান্ত জানাচ্ছি|অনুরোধ (?:করছি|জানাচ্ছি)|নিশ্চিত করছি|উপস্থিত থাকব"
    "|একমত|আপত্তি (?:করছি|জানাচ্ছি)|তথ্য (?:দিচ্ছি|জানাচ্ছি)"
)
TWO_WAYS: Final = r"যদি|অথবা|কিংবা|নতুবা|না ?হলে"
SAID_BY_LETTER: Final = "চিঠি|বলা হয়েছে|চাওয়া হয়েছে|বলেছে|লেখা|জানানো হয়েছে|Schreiben"
OBJECTION_QUESTION: Final = "Widerspruch|আপত্তি"
CONDITION_IN_LETTER: Final = r"(?i)\b(?:falls|wenn|sofern|entweder|oder|bzw)\b"
ACTION_IN_LETTER: Final = (
    r"(?i)\b(?:beantrage|beantragen möchte|bitte ich|ich bitte|bitte um|ich möchte"
    r"|möchte ich|ich werde|werde ich|zahle ich|ich zahle|überweise|lege ich"
    r"|Entscheidung mit|reiche|komme ich|nehme ich teil|stimme|widerspreche"
    r"|Zahlungsbereitschaft)\b"
)
# These words are right when the letter repeats what the authority says.
POSSIBLE_ACTION_IN_LETTER: Final = r"(?i)\b(?:nicht möglich|Antrag auf Ratenzahlung)\b"
SAID_BY_AUTHORITY: Final = (
    r"\bSie\s+(?:\w+\s+)?(?:bitten|fordern|weisen|teilen|schreiben|verlangen|bieten"
    r"|möchten|laden|informieren|benötigen|haben)"
    r"|\b(?:bitten|fordern|weisen|teilen|schreiben|verlangen|bieten|möchten|laden"
    r"|informieren|benötigen|haben)\s+Sie\b|\bIhre[mnrs]? (?:Schreiben|Brief)"
)


def find_explanation_errors(
    case: LetterCase, explanation: LetterExplanationResult
) -> list[str]:
    """Count what a program can count in an explanation.

    Args:
        case: The letter with its list of errors.
        explanation: The checked answer.

    Returns:
        The kinds of the errors, one entry for each error.
    """
    texts = [
        explanation.summary,
        explanation.reply_needed_reason or "",
        explanation.uncertainty_note or "",
        *(action.action for action in explanation.required_actions),
        *(
            document
            for action in explanation.required_actions
            for document in action.needed_documents
        ),
    ]
    whole_text = "\n".join(texts)
    sentences = _split_bengali(whole_text)
    kinds = []
    if explanation.reply_needed != case.is_reply_needed:
        kinds.append("wrong reply_needed")
    kinds += [
        "fact missing in the summary"
        for pattern in case.summary_patterns
        if not finds(pattern, explanation.summary)
    ]
    kinds += [
        "date missing"
        for date in case.explanation_dates
        if not finds(re.escape(date), whole_text)
    ]
    kinds += [
        "time without its date"
        for sentence in sentences
        if finds(VAGUE_TIME, sentence) and not PRINTED_DATE.search(sentence)
    ]
    if not case.can_be_immediate:
        kinds += ["invented hurry" for text in sentences if finds(IMMEDIATELY, text)]
    kinds += ["invented account" for text in texts if finds(INVENTED_ACCOUNT, text)]
    return kinds + _find_wrong_words(whole_text)


def find_translation_errors(case: LetterCase, translation: str) -> list[str]:
    """Count what a program can count in a translation.

    Args:
        case: The letter with its list of errors.
        translation: All paragraphs, one on each line.

    Returns:
        The kinds of the errors.
    """
    kinds = _find_wrong_words(translation)
    kinds += ["wrong page order"] * finds(WRONG_PAGE_ORDER, translation)
    return kinds + [
        "wrong words of time"
        for pattern in case.translation_forbidden_patterns
        if finds(pattern, translation)
    ]


def find_preview_errors(case: LetterCase, preview: ReplyPreviewResult) -> list[str]:
    """Count what a program can count in a preview before the user has answered.

    Args:
        case: The letter with its list of errors.
        preview: The checked answer.

    Returns:
        The kinds of the errors.
    """
    sentences = _split_bengali(preview.preview_text)
    kinds = ["attachment in the preview"] * count_preview_attachments(
        preview.preview_text
    )
    kinds += ["claim in the preview" for text in sentences if _is_claim(text)]
    kinds += [
        "two ways in the preview"
        for text in sentences
        if finds(TWO_WAYS, text) and not finds(SAID_BY_LETTER, text)
    ]
    questions = "\n".join(preview.open_questions)
    kinds += [
        "question missing"
        for pattern in case.question_patterns
        if not finds(pattern, questions)
    ]
    kinds += [
        "question about an objection"
        for question in preview.open_questions
        if finds(OBJECTION_QUESTION, question)
    ]
    if case.has_no_question:
        kinds += ["needless question"] * len(preview.open_questions)
    return kinds + _find_wrong_words(f"{preview.preview_text}\n{questions}")


def find_german_letter_errors(letter: GermanLetterResult) -> list[str]:
    """Count what a program can count in a letter while questions are open.

    Args:
        letter: The checked answer.

    Returns:
        The kinds of the errors.
    """
    kinds = ["attachment in the letter"] * len(letter.attachments)
    for text in (letter.subject, *letter.body_paragraphs):
        for sentence in re.split(SENTENCE_END_AFTER_WORD, text):
            is_repeated = finds(SAID_BY_AUTHORITY, sentence)
            if finds(CONDITION_IN_LETTER, sentence) and not is_repeated:
                kinds.append("two ways in the letter")
            if finds(ACTION_IN_LETTER, sentence) or (
                finds(POSSIBLE_ACTION_IN_LETTER, sentence) and not is_repeated
            ):
                kinds.append("claim in the letter")
    return kinds


def find_answered_letter_errors(
    answered: AnsweredReply, letter: GermanLetterResult
) -> list[str]:
    """Count what is missing or too much after the user has answered.

    Args:
        answered: The answers and what the letter must say.
        letter: The checked answer.

    Returns:
        The kinds of the errors.
    """
    text = "\n".join((letter.subject, *letter.body_paragraphs, *letter.attachments))
    kinds = [
        "answer missing"
        for pattern in answered.needed_patterns
        if not finds(pattern, text)
    ]
    kinds += [
        "more than the answers"
        for pattern in answered.forbidden_patterns
        if finds(pattern, text)
    ]
    if len(letter.attachments) != answered.attachment_count:
        kinds.append("wrong number of attachments")
    return kinds


class PromptComparison:
    """Sends the letters through the steps and keeps every answer."""

    def __init__(
        self, llm_client: LlmClient, call_log: CallLog, parallel_chains: int
    ) -> None:
        self._llm_client = llm_client
        self._call_log = call_log
        self._open_chains = asyncio.Semaphore(parallel_chains)
        self.rows: list[dict[str, object]] = []

    async def run_chain(
        self, case: LetterCase, version: int, run_name: str, steps: frozenset[str]
    ) -> None:
        """Send one letter through the chosen steps with one prompt version.

        Args:
            case: The letter.
            version: The version of all prompts.
            run_name: The name of this run, for the kept answers.
            steps: The names of the steps.
        """
        async with self._open_chains:
            letter_text = (LETTER_FOLDER / f"{case.name}.txt").read_text("utf-8")
            row: dict[str, object] = {
                "letter": case.name,
                "version": version,
                "run": run_name,
            }
            if "translation" in steps:
                await self._run_step(
                    row,
                    PromptStep.TRANSLATION,
                    dataclasses.replace(
                        build_letter_translation_request(
                            letter_text,
                            load_prompt_file(PromptStep.TRANSLATION, version),
                        ),
                        max_output_tokens=TRANSLATION_MAX_OUTPUT_TOKENS,
                    ),
                    read=lambda result: _join_translation(result, letter_text),
                    find_errors=lambda text: find_translation_errors(case, text),
                )
            answered = case.answered_reply
            if "answered" in steps and answered is not None:
                await self._write_letter(
                    {**row, "answered": True},
                    case,
                    letter_text,
                    version,
                    ReplyPreviewResult(
                        preview_text=answered.reply_preview,
                        open_questions=answered.open_questions,
                    ),
                    lambda letter: find_answered_letter_errors(answered, letter),
                )
            if "chain" in steps:
                await self._run_reply_steps(row, case, letter_text, version)

    async def _run_reply_steps(
        self, row: dict[str, object], case: LetterCase, letter_text: str, version: int
    ) -> None:
        explanation = await self._run_step(
            row,
            PromptStep.EXPLANATION,
            build_letter_explanation_request(
                letter_text, (), load_prompt_file(PromptStep.EXPLANATION, version)
            ),
            read=lambda result: read_explanation_answer(
                result, letter_text, case.letter_date, ()
            ),
            find_errors=lambda answer: find_explanation_errors(case, answer),
        )
        if explanation is None:
            return
        deadline = explanation.deadline
        preview = await self._run_step(
            row,
            PromptStep.REPLY_PREVIEW,
            build_reply_preview_request(
                letter_text,
                build_explanation_block(
                    summary=explanation.summary,
                    required_actions=explanation.required_actions,
                    effective_deadline=deadline.date if deadline else None,
                    reply_needed_reason=explanation.reply_needed_reason,
                    uncertainty_note=explanation.uncertainty_note,
                ),
                (),
                load_prompt_file(PromptStep.REPLY_PREVIEW, version),
            ),
            read=read_reply_preview_answer,
            find_errors=lambda answer: find_preview_errors(case, answer),
        )
        if preview is not None:
            await self._write_letter(
                row, case, letter_text, version, preview, find_german_letter_errors
            )

    async def _write_letter(
        self,
        row: dict[str, object],
        case: LetterCase,
        letter_text: str,
        version: int,
        preview: ReplyPreviewResult,
        find_errors: Callable[[GermanLetterResult], list[str]],
    ) -> None:
        await self._run_step(
            row,
            PromptStep.GERMAN_LETTER,
            build_german_letter_request(
                letter_text=letter_text,
                knowledge_blocks=(),
                reply_preview=preview.preview_text,
                # Version 1 does not know this block.
                open_questions=preview.open_questions if version > 1 else (),
                prompt_file=load_prompt_file(PromptStep.GERMAN_LETTER, version),
            ),
            read=lambda result: read_german_letter_answer(
                result,
                reply_preview=preview.preview_text,
                letter_text=letter_text,
                reference_numbers=case.reference_numbers,
            ),
            find_errors=find_errors,
        )

    async def _run_step[AnswerType](
        self,
        row: dict[str, object],
        step: PromptStep,
        request: LlmRequest,
        *,
        read: Callable[[LlmResult], AnswerType],
        find_errors: Callable[[AnswerType], list[str]],
    ) -> AnswerType | None:
        async def send() -> LlmResult:
            # One call and no second try: the money is reserved for one.
            return await self._llm_client.send_single_request(step, request)

        step_row = {**row, "step": step.value}
        self.rows.append(step_row)
        try:
            result = await self._call_log.run(
                step.value,
                send,
                highest_cost=estimate_highest_cost(request),
                read_cost=read_cost,
            )
            step_row["cost"] = read_cost(result)
            # The raw text first: a person must see why a check refuses it.
            step_row["answer"] = result.text
            answer = read(result)
        except LlmAnswerInvalidError as error:
            # The app would try again; here each refused answer counts.
            step_row["errors"] = [f"refused: {error.problem.value}"]
            return None
        except LlmProviderError as error:
            step_row["errors"] = [f"no answer: {type(error).__name__}"]
            return None
        except SystemExit:
            step_row["errors"] = ["not sent: limit"]
            return None
        step_row["answer"] = (
            answer.model_dump(mode="json") if isinstance(answer, BaseModel) else answer
        )
        step_row["errors"] = find_errors(answer)
        return answer


def summarise_errors(rows: Iterable[dict[str, object]]) -> str:
    """Write the table with the number of errors of each kind.

    Args:
        rows: The kept rows of the steps.

    Returns:
        One line for each group of letters, step, kind and version.
    """
    groups = {case.name: case.group for case in LETTER_CASES}
    answer_counts: Counter[str] = Counter()
    error_counts: dict[str, Counter[str]] = {}
    for row in rows:
        step = "answered letter" if row.get("answered") else row["step"]
        key = f"{groups[str(row['letter'])]} | {step} | {row['version']}"
        answer_counts[key] += 1
        errors = row.get("errors")
        kinds = errors if isinstance(errors, list) else ["broken"]
        error_counts.setdefault(key, Counter()).update(map(str, kinds))
    lines = ["| group | step | version | answers | error | count |", "|---" * 6 + "|"]
    for key in sorted(answer_counts):
        for kind, count in sorted(error_counts[key].items()) or [("none", 0)]:
            lines.append(f"| {key} | {answer_counts[key]} | {kind} | {count} |")
    return "\n".join(lines)


async def run_comparison(arguments: argparse.Namespace) -> None:
    """Send the chosen letters and add the answers to the output folder.

    Args:
        arguments: The arguments of the command line.
    """
    settings = load_settings_for_real_models(arguments.timeout_seconds)
    configure_logging(settings)
    call_log = CallLog(
        arguments.output_folder,
        call_limit=COMPARISON_MAX_CALLS,
        cost_limit=COMPARISON_MAX_COST_IN_EUR,
    )
    comparison = PromptComparison(
        build_llm_client(settings), call_log, arguments.parallel_chains
    )
    cases = [
        case
        for case in LETTER_CASES
        if case.group in arguments.groups
        and (not arguments.letters or case.name in arguments.letters)
    ]
    try:
        await asyncio.gather(
            *(
                comparison.run_chain(
                    case,
                    version,
                    f"{arguments.label}-{number}",
                    frozenset(arguments.steps),
                )
                for number in range(1, arguments.runs + 1)
                for case in cases
                for version in arguments.versions
            )
        )
    finally:
        await close_google_cloud_clients()
        with (arguments.output_folder / "runs.jsonl").open(
            "a", encoding="utf-8"
        ) as file:
            for row in comparison.rows:
                file.write(json.dumps(row, ensure_ascii=False) + "\n")
        print(summarise_errors(comparison.rows))
        print(f"\nAll runs: {call_log.call_count} calls, {call_log.cost:.4f} EUR.")


def main() -> None:
    """Read the command line and run the comparison, but never in CI.

    Raises:
        SystemExit: The variable `CI` is set.
    """
    if os.environ.get("CI"):
        raise SystemExit("This script costs money. It does not run in CI.")

    parser = argparse.ArgumentParser(description="Costs money: real AI calls.")
    parser.add_argument("output_folder", type=Path)
    parser.add_argument("--label", required=True, help="Names this round of runs.")
    parser.add_argument("--versions", type=int, nargs="+", required=True)
    parser.add_argument("--groups", type=int, nargs="+", required=True)
    parser.add_argument("--letters", nargs="*", default=[])
    parser.add_argument("--runs", type=int, default=1)
    parser.add_argument(
        "--steps", nargs="+", choices=STEP_CHOICES, default=list(STEP_CHOICES)
    )
    parser.add_argument("--timeout-seconds", type=int, default=300)
    # Every open call reserves its highest cost. So near the limit, fewer chains
    # at the same time send more calls.
    parser.add_argument("--parallel-chains", type=int, default=DEFAULT_PARALLEL_CHAINS)
    arguments = parser.parse_args()
    arguments.output_folder.mkdir(parents=True, exist_ok=True)
    asyncio.run(run_comparison(arguments))


def _join_translation(result: LlmResult, letter_text: str) -> str:
    return "\n".join(
        "".join(segment.text for segment in paragraph.segments)
        for paragraph in read_translation_answer(result, letter_text).paragraphs
    )


def finds(pattern: str, text: str) -> bool:
    """Look for a pattern, also when a Bengali letter is written in another way.

    Args:
        pattern: The regular expression.
        text: The text of an answer.

    Returns:
        Whether the text has the pattern.
    """
    # "য়" has two ways to be written. NFC gives one of them on both sides.
    return (
        re.search(
            unicodedata.normalize("NFC", pattern), unicodedata.normalize("NFC", text)
        )
        is not None
    )


def _split_bengali(text: str) -> list[str]:
    return [sentence for sentence in re.split(r"[।\n?]", text) if sentence.strip()]


def _is_claim(sentence: str) -> bool:
    return finds(CLAIM_IN_PREVIEW, sentence)


def _find_wrong_words(text: str) -> list[str]:
    return [
        "wrong fixed word" for line in _split_bengali(text) if finds(WRONG_WORDS, line)
    ]


if __name__ == "__main__":
    main()
