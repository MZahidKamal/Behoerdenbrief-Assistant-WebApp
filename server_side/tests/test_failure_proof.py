"""Throwaway test that must fail in CI (T-063 failure proof)."""


def test_failure_proof_fails_when_ci_runs() -> None:
    expected_number: int = 1
    actual_number: int = 2

    assert actual_number == expected_number
