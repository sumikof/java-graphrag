"""Embedding generation service using the OpenAI embeddings API."""

import logging

from openai import OpenAI

logger = logging.getLogger(__name__)


class EmbeddingService:
    def __init__(
        self,
        api_key: str,
        base_url: str,
        model: str,
        dimensions: int,
        batch_size: int = 100,
    ):
        self._client = OpenAI(api_key=api_key, base_url=base_url)
        self._model = model
        self._dimensions = dimensions
        self._batch_size = batch_size

    def embed_text(self, text: str) -> list[float]:
        """Embed a single text string. Returns vector."""
        response = self._client.embeddings.create(
            input=[text],
            model=self._model,
            dimensions=self._dimensions,
        )
        return response.data[0].embedding

    def embed_batch(self, texts: list[str]) -> list[list[float]]:
        """Embed multiple texts in batches. Returns list of vectors in same order."""
        if not texts:
            return []
        results = []
        for i in range(0, len(texts), self._batch_size):
            batch = texts[i : i + self._batch_size]
            response = self._client.embeddings.create(
                input=batch,
                model=self._model,
                dimensions=self._dimensions,
            )
            # API returns results sorted by index, preserve order
            sorted_data = sorted(response.data, key=lambda x: x.index)
            results.extend([item.embedding for item in sorted_data])
        return results
