"""Invented contents of a seed file, as `tomllib` returns them (T-192)."""

from collections.abc import Sequence
from pathlib import Path
from typing import Any

from app.initial_data_seed import InitialData
from app.initial_knowledge_sources import SEED_FOLDER_CONTEXT_KEY

INVENTED_TEXT_FILE = "texts/invented.txt"
INVENTED_TEXT = "Ein erfundener Text über eine Frist."
INVENTED_PAGE_URL = "https://www.gesetze-im-internet.de/sgb_1/__60.html"


def build_authority_entry(
    seed_key: str = "authority:jobcenter", **changed_values: object
) -> dict[str, Any]:
    """Build one `[[authorities]]` entry with the name `Jobcenter`."""
    return {
        "seed_key": seed_key,
        "display_name": "Jobcenter",
        "alternative_names": ["Invented other name"],
        "is_active": True,
    } | changed_values


def build_web_page_entry(
    seed_key: str = "source:jobcenter:page", **changed_values: object
) -> dict[str, Any]:
    """Build one `[[web_pages]]` entry of the invented Jobcenter."""
    return {
        "seed_key": seed_key,
        "authority": "authority:jobcenter",
        "title": "Invented page",
        "source_url": INVENTED_PAGE_URL,
    } | changed_values


def build_text_block_entry(
    seed_key: str = "source:jobcenter:text", **changed_values: object
) -> dict[str, Any]:
    """Build one `[[text_blocks]]` entry of the invented Jobcenter."""
    return {
        "seed_key": seed_key,
        "authority": "authority:jobcenter",
        "title": "Invented text",
        "text_file": INVENTED_TEXT_FILE,
    } | changed_values


def build_seed_content(
    *,
    authorities: Sequence[dict[str, Any]] | None = None,
    web_pages: Sequence[dict[str, Any]] = (),
    text_blocks: Sequence[dict[str, Any]] = (),
) -> dict[str, Any]:
    """Build a whole seed file with two invented plans.

    Without `authorities` it holds only the invented Jobcenter.
    """
    return {
        "authorities": (
            [build_authority_entry()] if authorities is None else list(authorities)
        ),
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
        "web_pages": list(web_pages),
        "text_blocks": list(text_blocks),
    }


def write_seed_text(
    seed_folder: Path, text: str = INVENTED_TEXT, text_file: str = INVENTED_TEXT_FILE
) -> None:
    """Write one text block below the invented seed folder."""
    text_file_path = seed_folder / text_file
    text_file_path.parent.mkdir(parents=True, exist_ok=True)
    text_file_path.write_text(text, encoding="utf-8")


def check_seed_content(content: dict[str, Any], seed_folder: Path) -> InitialData:
    """Check an invented content with the rules of the real seed file."""
    return InitialData.model_validate(
        content, context={SEED_FOLDER_CONTEXT_KEY: seed_folder}
    )
