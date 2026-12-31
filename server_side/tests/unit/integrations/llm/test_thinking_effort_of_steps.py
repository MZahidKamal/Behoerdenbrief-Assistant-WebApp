"""Unit test: every AI step says how much the model thinks (MEMORY D-339).

The test reads the code of the steps. The default of the field would hide a step
that forgot it.
"""

import ast
from pathlib import Path

import allure

import app

pytestmark = [allure.feature("server")]


def _read_thinking_efforts(file: Path) -> list[str | None]:
    # One entry for each `LlmRequest(…)` of the file; `None` without the field.
    calls = [
        node
        for node in ast.walk(ast.parse(file.read_text(encoding="utf-8")))
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "LlmRequest"
    ]
    return [
        next(
            (
                ast.unparse(keyword.value)
                for keyword in call.keywords
                if keyword.arg == "thinking_effort"
            ),
            None,
        )
        for call in calls
    ]


def test_every_step_names_its_thinking_effort_and_uses_low() -> None:
    allure.dynamic.story("RAG §7.3")
    features_folder = Path(app.__file__).parent / "features"

    efforts_by_file = {
        file.relative_to(features_folder).as_posix(): efforts
        for file in features_folder.rglob("*.py")
        if (efforts := _read_thinking_efforts(file))
    }

    # Only the evaluation (T-352) decides about MEDIUM.
    assert efforts_by_file == {
        step_file: ["LlmThinkingEffort.LOW"]
        for step_file in (
            "letters/authority_recognition.py",
            "letters/letter_explanation.py",
            "letters/letter_reading.py",
            "letters/letter_translation.py",
            "replies/explanation_chat_answer.py",
            "replies/german_letter.py",
            "replies/reply_chat_answer.py",
            "replies/reply_preview.py",
        )
    }
