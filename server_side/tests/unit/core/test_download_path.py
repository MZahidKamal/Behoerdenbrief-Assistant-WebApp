"""Unit tests for the download path in `app/core/download_path.py`."""

import allure
import pytest

from app.core.download_path import mask_download_token

pytestmark = [allure.feature("server")]


@pytest.mark.parametrize(
    ("text", "expected_text"),
    [
        ("/api/v1/downloads/invented-token", "/api/v1/downloads/***"),
        ("/api/v1/downloads/invented-token?a=b", "/api/v1/downloads/***?a=b"),
        ("/api/v1/downloads/invented-token/more", "/api/v1/downloads/***/more"),
        ("GET /api/v1/downloads/invented-token 200", "GET /api/v1/downloads/*** 200"),
        ("/api/v1/downloads/", "/api/v1/downloads/"),
        ("/api/v1/letters/42", "/api/v1/letters/42"),
    ],
)
def test_mask_download_token_hides_only_token_when_text_has_path(
    text: str, expected_text: str
) -> None:
    allure.dynamic.story("SECURITY §15")

    # Act and assert
    assert mask_download_token(text) == expected_text
