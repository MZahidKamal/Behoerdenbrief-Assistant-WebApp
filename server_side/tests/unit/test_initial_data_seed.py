"""Unit tests: the checked plans of the seed file (T-204, DATA_MODEL §12).

The command itself is tested in `test_command_line.py`, and the inserted rows
in `tests/integration/test_seed_initial_data_command.py`.
"""

from typing import Any

import allure
import pytest
from pydantic import ValidationError

from app.command_line import DEFAULT_SEED_FILE_PATH
from app.initial_data_seed import InitialData, load_initial_data

pytestmark = [allure.feature("billing")]

SEED_DATA_STORY = "DATA_MODEL §12"
POSTGRES_INTEGER_OVERFLOW = 2_147_483_648


def _build_seed_content(
    changed_section: str | None = None, **changed_values: object
) -> dict[str, Any]:
    # The content as `tomllib` returns it: plain texts, numbers and booleans.
    content: dict[str, Any] = {
        "authorities": [],
        "trial_plan": {
            "display_name": "Invented trial",
            "trial_duration_days": 14,
            "transaction_limit": 3,
            "limit_scope": "per_authority",
            "chat_message_limit_per_letter": 4,
            "is_active": True,
        },
        "paid_plan": {
            "display_name": "Invented plan",
            "transaction_limit": 7,
            "limit_scope": "total",
            "chat_message_limit_per_letter": 9,
            "is_active": True,
            "price_amount_cents": 650,
            "currency": "EUR",
        },
    }
    if changed_section is not None:
        content[changed_section] |= changed_values
    return content


def _read_errors(content: dict[str, Any]) -> list[tuple[tuple[int | str, ...], str]]:
    # The place and the kind of every broken rule.
    with pytest.raises(ValidationError) as error_information:
        InitialData.model_validate(content)
    return [
        (error["loc"], error["type"])
        for error in error_information.value.errors(include_url=False)
    ]


def test_default_seed_file_holds_the_two_launch_plans() -> None:
    allure.dynamic.story(SEED_DATA_STORY)

    # Act
    initial_data = load_initial_data(DEFAULT_SEED_FILE_PATH)

    # Assert: the values of DATA_MODEL §12, typed here as the oracle.
    assert initial_data.trial_plan.model_dump() == {
        "display_name": "Free trial",
        "trial_duration_days": 30,
        "transaction_limit": 5,
        "limit_scope": "total",
        "chat_message_limit_per_letter": 20,
        "is_active": True,
    }
    assert initial_data.paid_plan.model_dump() == {
        "display_name": "Monthly",
        "transaction_limit": 15,
        "limit_scope": "total",
        "chat_message_limit_per_letter": 20,
        "is_active": True,
        "price_amount_cents": 499,
        "currency": "EUR",
    }


@pytest.mark.parametrize("section", ["trial_plan", "paid_plan"])
def test_seed_file_is_refused_when_a_plan_section_is_missing(section: str) -> None:
    allure.dynamic.story(SEED_DATA_STORY)

    # Arrange
    content = _build_seed_content()
    del content[section]

    # Act and assert
    assert _read_errors(content) == [((section,), "missing")]


@pytest.mark.parametrize(
    ("section", "key"),
    [
        *(
            (section, key)
            for section in ("trial_plan", "paid_plan")
            for key in (
                "display_name",
                "transaction_limit",
                "limit_scope",
                "chat_message_limit_per_letter",
                "is_active",
            )
        ),
        ("trial_plan", "trial_duration_days"),
        # A paid plan never comes without its price.
        ("paid_plan", "price_amount_cents"),
        ("paid_plan", "currency"),
    ],
)
def test_seed_file_is_refused_when_a_value_of_a_plan_is_missing(
    section: str, key: str
) -> None:
    allure.dynamic.story(SEED_DATA_STORY)

    # Arrange
    content = _build_seed_content()
    del content[section][key]

    # Act and assert
    assert _read_errors(content) == [((section, key), "missing")]


@pytest.mark.parametrize(
    ("section", "key", "value"),
    [
        pytest.param("trial_plan", "price_amount_cents", 499, id="trial with price"),
        pytest.param("trial_plan", "currency", "EUR", id="trial with currency"),
        pytest.param("paid_plan", "trial_duration_days", 30, id="paid with days"),
        pytest.param("trial_plan", "transaction_limits", 5, id="typing mistake"),
        pytest.param("paid_plan", "stripe_product_id", "prod_1", id="id of Stripe"),
    ],
)
def test_seed_file_is_refused_when_a_plan_has_an_unknown_key(
    section: str, key: str, value: object
) -> None:
    allure.dynamic.story(SEED_DATA_STORY)

    # Act
    errors = _read_errors(_build_seed_content(section, **{key: value}))

    # Assert
    assert errors == [((section, key), "extra_forbidden")]


@pytest.mark.parametrize(
    ("section", "key", "value", "error_type"),
    [
        # The limits of the table (DATA_MODEL §3.8).
        ("paid_plan", "display_name", "", "string_too_short"),
        ("paid_plan", "display_name", "   ", "string_too_short"),
        ("paid_plan", "display_name", "a" * 101, "string_too_long"),
        ("trial_plan", "trial_duration_days", 0, "greater_than_equal"),
        ("trial_plan", "trial_duration_days", 366, "less_than_equal"),
        ("paid_plan", "transaction_limit", 0, "greater_than_equal"),
        ("paid_plan", "chat_message_limit_per_letter", -1, "greater_than_equal"),
        ("paid_plan", "price_amount_cents", 0, "greater_than_equal"),
        ("paid_plan", "limit_scope", "per_letter", "enum"),
        ("paid_plan", "currency", "USD", "enum"),
        # More than the column can hold.
        *(
            ("paid_plan", key, POSTGRES_INTEGER_OVERFLOW, "less_than_equal")
            for key in (
                "transaction_limit",
                "chat_message_limit_per_letter",
                "price_amount_cents",
            )
        ),
        # Strict: another type is never turned into the right one.
        ("paid_plan", "price_amount_cents", "499", "int_type"),
        ("paid_plan", "price_amount_cents", 4.0, "int_type"),
        ("paid_plan", "transaction_limit", True, "int_type"),
        ("trial_plan", "trial_duration_days", "30", "int_type"),
        ("trial_plan", "is_active", "true", "bool_type"),
        ("trial_plan", "is_active", 1, "bool_type"),
    ],
)
def test_seed_file_is_refused_when_a_value_breaks_a_rule_of_the_table(
    section: str, key: str, value: object, error_type: str
) -> None:
    allure.dynamic.story(SEED_DATA_STORY)

    # Act
    errors = _read_errors(_build_seed_content(section, **{key: value}))

    # Assert
    assert errors == [((section, key), error_type)]


@pytest.mark.parametrize(
    ("section", "key", "value"),
    [
        ("paid_plan", "display_name", "ä" * 100),
        ("trial_plan", "trial_duration_days", 1),
        ("trial_plan", "trial_duration_days", 365),
        ("paid_plan", "transaction_limit", 1),
        ("paid_plan", "chat_message_limit_per_letter", 0),
        ("paid_plan", "price_amount_cents", 1),
        ("paid_plan", "limit_scope", "per_authority"),
    ],
)
def test_seed_file_accepts_the_first_and_last_allowed_value(
    section: str, key: str, value: object
) -> None:
    allure.dynamic.story(SEED_DATA_STORY)

    # Act
    initial_data = InitialData.model_validate(
        _build_seed_content(section, **{key: value})
    )

    # Assert
    assert initial_data.model_dump()[section][key] == value


def test_seed_file_trims_the_name_of_a_plan() -> None:
    allure.dynamic.story(SEED_DATA_STORY)

    # Act
    initial_data = InitialData.model_validate(
        _build_seed_content("paid_plan", display_name="  Invented plan ")
    )

    # Assert: the table refuses a name with outer spaces.
    assert initial_data.paid_plan.display_name == "Invented plan"
