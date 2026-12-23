"""Unit tests for loading the versioned prompt files."""

import re
from pathlib import Path

import allure
import pytest

from app.integrations.llm.prompt_files import (
    PROMPT_FILES_DIRECTORY,
    PromptFileInvalidError,
    PromptStep,
    load_prompt_file,
)

pytestmark = [allure.feature("server")]

# The rule these tests check (RULES §10.3).
PROMPT_FILE_STORY = "RAG §7.1"

RAG_DOCUMENT = Path(__file__).parents[5] / "docs" / "RAG.md"

INVENTED_PROMPT = "You explain invented letters.\n"


def _write_prompt_file(
    directory: Path, content: bytes, file_name: str = "explanation_v1.md"
) -> None:
    (directory / file_name).write_bytes(content)


def _read_file_stems_of_rag_section() -> list[str]:
    document_text = RAG_DOCUMENT.read_text(encoding="utf-8")
    section = document_text.split("\n### 7.1 ")[1].split("\n### 7.2 ")[0]
    # The first file name of each table row, without the version.
    return re.findall(r"^\|[^|]+\| `([a-z_]+)_v1\.md`", section, flags=re.MULTILINE)


def test_prompt_steps_fit_the_file_names_in_the_document() -> None:
    allure.dynamic.story(PROMPT_FILE_STORY)

    file_stems = _read_file_stems_of_rag_section()

    assert sorted(file_stems) == sorted(PromptStep)


@pytest.mark.parametrize("prompt_step", list(PromptStep))
def test_load_prompt_file_returns_text_and_prompt_version(
    prompt_step: PromptStep, tmp_path: Path
) -> None:
    allure.dynamic.story(PROMPT_FILE_STORY)
    _write_prompt_file(
        tmp_path, INVENTED_PROMPT.encode(), file_name=f"{prompt_step.value}_v12.md"
    )

    prompt_file = load_prompt_file(prompt_step, 12, tmp_path)

    assert prompt_file.text == INVENTED_PROMPT
    assert prompt_file.prompt_version == f"{prompt_step.value}_v12"


def test_load_prompt_file_keeps_versions_apart(tmp_path: Path) -> None:
    allure.dynamic.story(PROMPT_FILE_STORY)
    _write_prompt_file(tmp_path, b"old text", file_name="explanation_v1.md")
    _write_prompt_file(tmp_path, b"new text", file_name="explanation_v2.md")

    first_version = load_prompt_file(PromptStep.EXPLANATION, 1, tmp_path)
    second_version = load_prompt_file(PromptStep.EXPLANATION, 2, tmp_path)

    assert (first_version.text, second_version.text) == ("old text", "new text")
    # Exactly the form that `token_usages` stores (DATA_MODEL §3.4).
    assert first_version.prompt_version == "explanation_v1"
    assert second_version.prompt_version == "explanation_v2"


def test_load_prompt_file_reads_the_file_only_once(tmp_path: Path) -> None:
    allure.dynamic.story(PROMPT_FILE_STORY)
    _write_prompt_file(tmp_path, b"first text")
    load_prompt_file(PromptStep.EXPLANATION, 1, tmp_path)

    _write_prompt_file(tmp_path, b"changed text")

    prompt_file = load_prompt_file(PromptStep.EXPLANATION, 1, tmp_path)
    assert prompt_file.text == "first text"


def test_load_prompt_file_changes_windows_line_breaks(tmp_path: Path) -> None:
    allure.dynamic.story(PROMPT_FILE_STORY)
    _write_prompt_file(tmp_path, b"line 1\r\nline 2\r\n")

    prompt_file = load_prompt_file(PromptStep.EXPLANATION, 1, tmp_path)

    assert prompt_file.text == "line 1\nline 2\n"


def test_load_prompt_file_reads_bengali_text(tmp_path: Path) -> None:
    allure.dynamic.story(PROMPT_FILE_STORY)
    _write_prompt_file(tmp_path, "সহজ বাংলা".encode())

    prompt_file = load_prompt_file(PromptStep.EXPLANATION, 1, tmp_path)

    assert prompt_file.text == "সহজ বাংলা"


def test_load_prompt_file_refuses_a_missing_file(tmp_path: Path) -> None:
    allure.dynamic.story(PROMPT_FILE_STORY)

    with pytest.raises(PromptFileInvalidError, match=r"explanation_v1\.md.*missing"):
        load_prompt_file(PromptStep.EXPLANATION, 1, tmp_path)


def test_load_prompt_file_uses_the_folder_of_the_app_by_default() -> None:
    allure.dynamic.story(PROMPT_FILE_STORY)

    # No prompt will ever have this version, so the file is always missing.
    with pytest.raises(PromptFileInvalidError, match=r"explanation_v999999\.md"):
        load_prompt_file(PromptStep.EXPLANATION, 999999)
    assert PROMPT_FILES_DIRECTORY.is_dir()
    assert PROMPT_FILES_DIRECTORY.parts[-3:] == ("integrations", "llm", "prompts")


@pytest.mark.parametrize("content", [b"", b" \r\n\t\n"])
def test_load_prompt_file_refuses_an_empty_file(content: bytes, tmp_path: Path) -> None:
    allure.dynamic.story(PROMPT_FILE_STORY)
    _write_prompt_file(tmp_path, content)

    with pytest.raises(PromptFileInvalidError, match=r"explanation_v1\.md.*empty"):
        load_prompt_file(PromptStep.EXPLANATION, 1, tmp_path)


def test_load_prompt_file_refuses_a_file_that_is_not_utf_8(tmp_path: Path) -> None:
    allure.dynamic.story(PROMPT_FILE_STORY)
    _write_prompt_file(tmp_path, "Invented rule: Gebühr".encode("latin-1"))

    with pytest.raises(PromptFileInvalidError, match=r"explanation_v1\.md") as raised:
        load_prompt_file(PromptStep.EXPLANATION, 1, tmp_path)

    assert "UTF-8" in str(raised.value)
    assert "Invented rule" not in str(raised.value)


@pytest.mark.parametrize("version_number", [0, -1])
def test_load_prompt_file_refuses_a_version_below_one(
    version_number: int, tmp_path: Path
) -> None:
    allure.dynamic.story(PROMPT_FILE_STORY)
    # The file exists, so only the version number can be the problem.
    file_name = f"explanation_v{version_number}.md"
    _write_prompt_file(tmp_path, b"Invented text", file_name=file_name)

    with pytest.raises(PromptFileInvalidError, match="at least 1") as raised:
        load_prompt_file(PromptStep.EXPLANATION, version_number, tmp_path)

    assert file_name in str(raised.value)
