"""Unit tests: choose the embedding provider from the settings (T-184)."""

import allure
import pytest

from app.core.config import InvalidSettingsError, Settings, load_settings
from app.integrations.embeddings.fake import FakeEmbeddingProvider
from app.integrations.embeddings.model import build_embedding_model

pytestmark = [allure.feature("knowledge")]

SETTINGS_STORY = "RAG §11"


def _build_settings(**changed_values: object) -> Settings:
    # Both values are always set here, so the environment of this computer
    # cannot change a test.
    embedding_values: dict[str, object] = {
        "llm_provider": "fake",
        "embedding_model": "example-embedding-model",
    }
    return load_settings(environment_file=None).model_copy(
        update=embedding_values | changed_values
    )


def test_build_embedding_model_gives_the_fake_with_the_names_of_the_settings() -> None:
    allure.dynamic.story(SETTINGS_STORY)

    # Act
    embedding_model = build_embedding_model(_build_settings())

    # Assert
    assert isinstance(embedding_model.provider, FakeEmbeddingProvider)
    assert embedding_model.provider_name == "fake"
    assert embedding_model.model_name == "example-embedding-model"


@pytest.mark.parametrize(
    ("llm_provider", "expected_message"),
    [
        (None, "Missing settings: LLM_PROVIDER."),
        (
            "vertex_gemini",
            "LLM_PROVIDER: the provider vertex_gemini is not available yet.",
        ),
    ],
)
def test_build_embedding_model_names_the_setting_without_a_provider(
    llm_provider: str | None, expected_message: str
) -> None:
    allure.dynamic.story(SETTINGS_STORY)

    # Act
    with pytest.raises(InvalidSettingsError) as raised:
        build_embedding_model(_build_settings(llm_provider=llm_provider))

    # Assert
    assert str(raised.value) == expected_message
