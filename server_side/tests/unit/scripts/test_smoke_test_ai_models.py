"""Unit tests: the script with real AI calls cannot cost money by mistake (T-149).

No test makes a call.
"""

import json
import sys
from pathlib import Path

import allure
import pytest

from scripts import smoke_test_ai_models
from scripts.smoke_test_ai_models import MAX_CALLS, MAX_COST_IN_EUR, CallLog

pytestmark = [allure.feature("server")]


def test_script_refuses_to_run_in_ci(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    allure.dynamic.story("RAG §11")

    # Arrange: GitHub sets this variable. A real start would read the settings.
    started_runs: list[object] = []

    async def record_run(arguments: object) -> None:
        started_runs.append(arguments)

    monkeypatch.setattr(smoke_test_ai_models, "run_smoke_test", record_run)
    monkeypatch.setattr(sys, "argv", ["script", str(tmp_path), str(tmp_path / "out")])
    monkeypatch.setenv("CI", "true")

    # Act and assert
    with pytest.raises(SystemExit, match="does not run in CI"):
        smoke_test_ai_models.main()
    assert started_runs == []

    # The same command starts without the variable, so it was the reason.
    monkeypatch.delenv("CI")
    smoke_test_ai_models.main()
    assert len(started_runs) == 1


@pytest.mark.parametrize(
    ("spent_calls", "spent_cost"),
    [(MAX_CALLS, 0.0), (0, MAX_COST_IN_EUR - 0.01)],
    ids=["calls", "cost"],
)
async def test_script_sends_nothing_over_its_limits(
    spent_calls: int, spent_cost: float, tmp_path: Path
) -> None:
    allure.dynamic.story("RAG §11")

    # Arrange: earlier runs with the same folder have used the budget.
    state = {"call_count": spent_calls, "cost": spent_cost}
    (tmp_path / "budget.json").write_text(json.dumps(state), encoding="utf-8")
    sent_calls: list[str] = []

    async def send() -> str:
        sent_calls.append("sent")
        return "answer"

    # Act and assert
    with pytest.raises(SystemExit, match="limit of calls or cost"):
        await CallLog(tmp_path).run(
            "step", send, highest_cost=0.02, read_cost=lambda _answer: 0.02
        )
    assert sent_calls == []
