"""Choose the embedding model from the settings (RAG §2, §11)."""

from dataclasses import dataclass
from functools import partial

from app.core.config import InvalidSettingsError, Settings
from app.integrations.embeddings.base import EmbeddingProvider
from app.integrations.embeddings.fake import FakeEmbeddingProvider
from app.integrations.embeddings.vertex_gemini import VertexGeminiEmbeddingProvider
from app.integrations.google_cloud import (
    get_google_cloud_client,
    read_google_cloud_access,
)


@dataclass(frozen=True, kw_only=True)
class EmbeddingModel:
    """The provider and the model that make the vectors.

    Attributes:
        provider: Sends the texts to the model.
        provider_name: The name of the provider, for the token usage.
        model_name: The model that answers.
    """

    provider: EmbeddingProvider
    provider_name: str
    model_name: str

    @property
    def full_name(self) -> str:
        """Provider and model in one text, for example `fake/example-model`.

        Only vectors with the same full name can be compared (RAG §6.1).
        """
        return f"{self.provider_name}/{self.model_name}"


def build_embedding_model(settings: Settings) -> EmbeddingModel:
    """Build the provider that the settings name.

    The setting is optional at the start of the app, so this function checks
    it. The vectors of the fake have no meaning, and the settings refuse the
    fake in production.

    Args:
        settings: The app settings.

    Returns:
        A new provider with its names.

    Raises:
        InvalidSettingsError: The provider is missing, or a setting that the
            real provider needs. The message names only the variables.
    """
    if settings.llm_provider is None:
        raise InvalidSettingsError("Missing settings: LLM_PROVIDER.")

    provider: EmbeddingProvider = FakeEmbeddingProvider()
    if settings.llm_provider == "vertex_gemini":
        access = read_google_cloud_access(settings, settings.embedding_location)
        provider = VertexGeminiEmbeddingProvider(
            get_client=partial(get_google_cloud_client, access),
            timeout_seconds=settings.llm_timeout_seconds,
        )

    return EmbeddingModel(
        provider=provider,
        provider_name=settings.llm_provider,
        model_name=settings.embedding_model,
    )
