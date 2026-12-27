"""Unit tests: choose the embedding provider from the settings (T-184, T-149)."""

import allure
import pytest
from pydantic import SecretStr

from app.core.config import InvalidSettingsError, Settings, load_settings
from app.integrations.embeddings import model as model_module
from app.integrations.embeddings.base import (
    EmbeddingProviderUnavailableError,
    EmbeddingRequest,
    EmbeddingTaskType,
    EmbeddingText,
)
from app.integrations.embeddings.fake import FakeEmbeddingProvider
from app.integrations.embeddings.model import build_embedding_model
from app.integrations.google_cloud import GoogleCloudAccess
from tests.support.fake_google_cloud import (
    PROJECT_ID,
    build_access,
    build_credentials_text,
)

pytestmark = [allure.feature("knowledge")]

SETTINGS_STORY = "RAG §11"


def _build_settings(**changed_values: object) -> Settings:
    # These values are always set here, so the environment of this computer
    # cannot change a test.
    embedding_values: dict[str, object] = {
        "llm_provider": "fake",
        "embedding_model": "example-embedding-model",
        "google_cloud_project": None,
        "google_cloud_credentials_json": None,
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
            "Missing settings: GOOGLE_CLOUD_PROJECT, GOOGLE_CLOUD_CREDENTIALS_JSON.",
        ),
    ],
)
def test_build_embedding_model_names_the_missing_settings(
    llm_provider: str | None, expected_message: str
) -> None:
    allure.dynamic.story(SETTINGS_STORY)

    # Act
    with pytest.raises(InvalidSettingsError) as raised:
        build_embedding_model(_build_settings(llm_provider=llm_provider))

    # Assert
    assert str(raised.value) == expected_message


async def test_build_embedding_model_uses_its_own_location_for_the_real_provider(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allure.dynamic.story("SECURITY §9.2")

    # Arrange: record the access that the provider asks a client for.
    used_accesses: list[GoogleCloudAccess] = []

    def refuse_client(access: GoogleCloudAccess) -> None:
        used_accesses.append(access)
        raise TimeoutError

    monkeypatch.setattr(model_module, "get_google_cloud_client", refuse_client)
    embedding_model = build_embedding_model(
        _build_settings(
            llm_provider="vertex_gemini",
            google_cloud_project=SecretStr(PROJECT_ID),
            google_cloud_credentials_json=SecretStr(build_credentials_text()),
            google_cloud_location="eu",
            embedding_location="europe-west4",
        )
    )

    # Act
    request = EmbeddingRequest(
        task_type=EmbeddingTaskType.RETRIEVAL_QUERY,
        texts=(EmbeddingText(text="Frist"),),
    )
    with pytest.raises(EmbeddingProviderUnavailableError):
        await embedding_model.provider.embed_texts(request, "example-model")

    # Assert: another full name, so every source is indexed again (D-331).
    assert used_accesses == [build_access("europe-west4")]
    assert embedding_model.full_name == "vertex_gemini/example-embedding-model"
