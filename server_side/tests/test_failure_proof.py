"""Throwaway test that must fail in CI (T-063 failure proof)."""


def test_failure_proof_fails_when_ci_runs() -> None:
    assert 1 == 2
