"""API tests: which signs the texts of an authority can have (API_DESIGN §1.12)."""

import tomllib
from uuid import uuid4

import allure
import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from sqlalchemy.ext.asyncio import AsyncEngine

from app.command_line import DEFAULT_SEED_FILE_PATH
from app.initial_data_seed import load_initial_data
from tests.factories.authorities import build_authority
from tests.support.admin_requests import (
    read_audit_rows,
    save_account_and_build_header,
)
from tests.support.database_rows import save_and_commit_rows
from tests.support.problem_details import read_field_errors

pytestmark = [allure.feature("authorities")]

TEXT_STORY = "API_DESIGN §1.12"
AUTHORITIES_PATH = "/api/v1/admin/authorities"
JOINER = "\u200d"


@pytest.mark.parametrize("method", ["POST", "PATCH"])
@pytest.mark.parametrize(
    ("changed_values", "pointer"),
    [
        ({"display_name": "A\x00B"}, "/display_name"),
        ({"alternative_names": ["Gut", "A\x00B"]}, "/alternative_names/1"),
        ({"description": "A\x00B"}, "/description"),
        ({"display_name": "A\nB"}, "/display_name"),
        ({"display_name": "A\u200bB"}, "/display_name"),
        ({"display_name": JOINER}, "/display_name"),
        ({"alternative_names": ["A\tB"]}, "/alternative_names/0"),
        ({"alternative_names": ["A\u202eB"]}, "/alternative_names/0"),
        ({"description": "A\x1bB"}, "/description"),
        ({"description": "A\x7fB"}, "/description"),
        ({"description": "A\x85B"}, "/description"),
    ],
    ids=[
        "nul_in_name",
        "nul_in_other_name",
        "nul_in_description",
        "line_break_in_name",
        "invisible_sign_in_name",
        "only_a_joiner_as_name",
        "tab_in_other_name",
        "direction_sign_in_other_name",
        "escape_in_description",
        "delete_in_description",
        "next_line_in_description",
    ],
)
async def test_authority_text_with_a_hidden_character_is_refused(
    changed_values: dict[str, object],
    pointer: str,
    method: str,
    server_error_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(TEXT_STORY)
    admin_id, header = await save_account_and_build_header(
        test_database_engine, signing_key
    )
    authority_id = uuid4()
    await save_and_commit_rows(
        test_database_engine, build_authority(id=authority_id, display_name="Bleibt")
    )
    is_creation = method == "POST"
    body = {"display_name": "Neu", "is_active": True} if is_creation else {}

    response = await server_error_client.request(
        method,
        AUTHORITIES_PATH if is_creation else f"{AUTHORITIES_PATH}/{authority_id}",
        json=body | changed_values,
        headers=header,
    )

    assert (response.status_code, response.json().get("code")) == (
        422,
        "validation_failed",
    )
    assert read_field_errors(response) == [(pointer, "invalid_format")]
    stored = await server_error_client.get(AUTHORITIES_PATH, headers=header)
    assert [item["display_name"] for item in stored.json()["items"]] == ["Bleibt"]
    assert await read_audit_rows(test_database_engine, admin_id) == []


async def test_authority_keeps_bengali_joiners_and_the_lines_of_its_description(
    access_level_client: httpx.AsyncClient,
    test_database_engine: AsyncEngine,
    signing_key: ec.EllipticCurvePrivateKey,
) -> None:
    allure.dynamic.story(TEXT_STORY)
    _, header = await save_account_and_build_header(test_database_engine, signing_key)
    texts = {
        "display_name": f"ক্{JOINER}ষ",
        "alternative_names": [f"র{JOINER}্য"],
        "description": f"Zeile 1\r\nZeile 2\n\tক্{JOINER}ষ",
    }

    response = await access_level_client.post(
        AUTHORITIES_PATH, json={"is_active": True} | texts, headers=header
    )

    assert response.status_code == 201
    answer = response.json()
    assert {name: answer[name] for name in texts} == texts


def test_every_authority_text_of_the_seed_file_passes_unchanged() -> None:
    allure.dynamic.story("DATA_MODEL §12")
    raw_data = tomllib.loads(DEFAULT_SEED_FILE_PATH.read_text(encoding="utf-8"))

    authorities = load_initial_data(DEFAULT_SEED_FILE_PATH).authorities

    assert authorities
    assert [
        (item.display_name, item.alternative_names, item.description)
        for item in authorities
    ] == [
        (
            item["display_name"],
            item.get("alternative_names", []),
            item.get("description"),
        )
        for item in raw_data["authorities"]
    ]
