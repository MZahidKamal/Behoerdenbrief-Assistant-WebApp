"""The numbers of the search in the official sources (RAG §6.1).

They are here and not in the feature `knowledge`, because an AI tool gets them
from its caller, and the tool format in `integrations/` must not import a
feature (ARCHITECTURE §5).
"""

from dataclasses import dataclass

from app.core.config import Settings


@dataclass(frozen=True, kw_only=True)
class SearchRules:
    """The numbers of the search (RAG §6.1).

    Attributes:
        candidates_per_method: How many chunks each query gets from each of the
            two searches.
        rrf_k: The constant of the fusion.
        min_similarity: Below this similarity of the best chunk, the retrieval
            is weak. A value exactly at the limit is not weak.
    """

    candidates_per_method: int
    rrf_k: int
    min_similarity: float

    @classmethod
    def from_settings(cls, settings: Settings) -> SearchRules:
        """Take the numbers from the settings.

        Args:
            settings: The app settings.

        Returns:
            The rules.
        """
        return cls(
            candidates_per_method=settings.retrieval_candidates_per_method,
            rrf_k=settings.rrf_k,
            min_similarity=settings.retrieval_min_similarity,
        )
