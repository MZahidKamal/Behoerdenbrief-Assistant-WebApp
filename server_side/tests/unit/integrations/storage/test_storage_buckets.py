"""Unit tests: the buckets in `supabase/config.toml` match the code.

The local Supabase creates its buckets from this file, and the app uses the
enum `StorageBucket`. These tests fail when only one of the two changes.
"""

import tomllib
from pathlib import Path

import allure
import pytest

from app.integrations.storage.base import STORAGE_BUCKET_RULES, StorageBucket

pytestmark = [allure.feature("server")]

BUCKET_STORY = "SECURITY §7"

SUPABASE_CONFIG_PATH = Path(__file__).parents[5] / "supabase" / "config.toml"

BYTES_PER_MEBIBYTE = 1024 * 1024


def _read_storage_config() -> dict[str, object]:
    config = tomllib.loads(SUPABASE_CONFIG_PATH.read_text(encoding="utf-8"))
    storage_config: dict[str, object] = config["storage"]
    return storage_config


def _read_bucket_configs() -> dict[str, dict[str, object]]:
    bucket_configs = _read_storage_config().get("buckets", {})
    assert isinstance(bucket_configs, dict)
    return bucket_configs


def _to_bytes(size_text: object) -> int:
    # The file uses only sizes such as "11MiB".
    assert isinstance(size_text, str)
    assert size_text.endswith("MiB")
    return int(size_text.removesuffix("MiB")) * BYTES_PER_MEBIBYTE


def test_supabase_config_has_exactly_the_buckets_of_the_enum() -> None:
    allure.dynamic.story(BUCKET_STORY)

    assert set(_read_bucket_configs()) == {
        "letters",
        "replies",
        "sources",
        "exports",
    }
    assert set(_read_bucket_configs()) == {bucket.value for bucket in StorageBucket}


def test_supabase_config_makes_every_bucket_private() -> None:
    allure.dynamic.story(BUCKET_STORY)

    # `public = false` must be written out, so nobody has to know the default.
    public_values = {
        name: bucket_config.get("public")
        for name, bucket_config in _read_bucket_configs().items()
    }
    assert public_values == {
        "letters": False,
        "replies": False,
        "sources": False,
        "exports": False,
    }


@pytest.mark.parametrize("bucket", list(StorageBucket))
def test_bucket_rules_match_the_supabase_config(bucket: StorageBucket) -> None:
    allure.dynamic.story(BUCKET_STORY)

    # Arrange: a bucket without its own limit has the general limit.
    bucket_config = _read_bucket_configs()[bucket.value]
    general_limit = _read_storage_config()["file_size_limit"]
    configured_limit = bucket_config.get("file_size_limit", general_limit)

    # Assert
    bucket_rules = STORAGE_BUCKET_RULES[bucket]
    assert bucket_rules.max_file_bytes == _to_bytes(configured_limit)
    assert bucket_config.get("allowed_mime_types") == [bucket_rules.content_type]


def test_only_the_letters_bucket_has_its_own_size_limit() -> None:
    allure.dynamic.story(BUCKET_STORY)

    own_limits = {
        name: bucket_config["file_size_limit"]
        for name, bucket_config in _read_bucket_configs().items()
        if "file_size_limit" in bucket_config
    }
    assert own_limits == {"letters": "11MiB"}
