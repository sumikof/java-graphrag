"""Document analyzer: chunk text documents into overlapping DocumentNodes."""

import logging
import re
from dataclasses import dataclass, field

from graph.models import DocumentNode

logger = logging.getLogger(__name__)


@dataclass
class DocumentAnalysisResult:
    chunks: list[DocumentNode] = field(default_factory=list)


class DocumentAnalyzer:
    """Split text documents into overlapping chunks and produce DocumentNode list."""

    def __init__(self, chunk_size: int = 1000, chunk_overlap: int = 200):
        self._chunk_size = chunk_size
        self._chunk_overlap = chunk_overlap

    def analyze_text(
        self,
        text: str,
        source_id: str,
        title: str,
        doc_type: str,
        url: str | None = None,
    ) -> DocumentAnalysisResult:
        """Split text into overlapping chunks and return DocumentNode list."""
        result = DocumentAnalysisResult()
        raw_chunks = self._split_text(text)
        for i, chunk_text in enumerate(raw_chunks):
            node = DocumentNode(
                id=f"{source_id}-chunk-{i}",
                source_id=source_id,
                title=title,
                content=chunk_text,
                doc_type=doc_type,
                url=url,
                chunk_index=i,
            )
            result.chunks.append(node)
        return result

    def analyze_file(self, file_path: str, source_id: str, doc_type: str) -> DocumentAnalysisResult:
        """Read a text file and analyze it."""
        import os
        title = os.path.basename(file_path)
        with open(file_path, "r", encoding="utf-8") as fh:
            text = fh.read()
        return self.analyze_text(text, source_id=source_id, title=title, doc_type=doc_type)

    # ------------------------------------------------------------------
    # Splitting logic
    # ------------------------------------------------------------------

    def _split_text(self, text: str) -> list[str]:
        """Split text into chunks of ~chunk_size chars with chunk_overlap overlap.

        Priority:
        1. Split at paragraph boundaries (\\n\\n)
        2. If a paragraph exceeds chunk_size, split at sentence boundaries ('. ')
        3. If still too large, hard-split at chunk_size

        Each chunk (except the first) is prepended with the last chunk_overlap
        characters of the previous chunk.
        """
        if not text or not text.strip():
            return []

        # Step 1: collect atomic units (sentences / paragraphs small enough to fit)
        units = self._get_units(text)
        if not units:
            return []

        # Step 2: assemble units into chunks respecting chunk_size
        raw_chunks = self._assemble_chunks(units)

        # Step 3: add overlap
        chunks_with_overlap = self._add_overlap(raw_chunks)

        return chunks_with_overlap

    def _get_units(self, text: str) -> list[str]:
        """Break text into small units using paragraph then sentence boundaries."""
        paragraphs = re.split(r"\n\n+", text)
        units: list[str] = []
        for para in paragraphs:
            para = para.strip()
            if not para:
                continue
            if len(para) <= self._chunk_size:
                units.append(para)
            else:
                # Split at sentence boundaries
                sentences = re.split(r"(?<=\. )", para)
                buf = ""
                for sent in sentences:
                    if len(buf) + len(sent) <= self._chunk_size:
                        buf += sent
                    else:
                        if buf:
                            units.append(buf.strip())
                        if len(sent) <= self._chunk_size:
                            buf = sent
                        else:
                            # Hard split
                            for start in range(0, len(sent), self._chunk_size):
                                units.append(sent[start : start + self._chunk_size])
                            buf = ""
                if buf:
                    units.append(buf.strip())
        return [u for u in units if u]

    def _assemble_chunks(self, units: list[str]) -> list[str]:
        """Merge units greedily into chunks no larger than chunk_size."""
        chunks: list[str] = []
        current = ""
        for unit in units:
            separator = " " if current else ""
            candidate = current + separator + unit
            if len(candidate) <= self._chunk_size:
                current = candidate
            else:
                if current:
                    chunks.append(current)
                current = unit
        if current:
            chunks.append(current)
        return chunks

    def _add_overlap(self, raw_chunks: list[str]) -> list[str]:
        """Prepend last chunk_overlap chars of previous chunk to each chunk."""
        if not raw_chunks or self._chunk_overlap <= 0:
            return raw_chunks

        result: list[str] = [raw_chunks[0]]
        for i in range(1, len(raw_chunks)):
            overlap_text = raw_chunks[i - 1][-self._chunk_overlap :]
            sep = "" if overlap_text.endswith((" ", "\n")) else " "
            result.append(overlap_text + sep + raw_chunks[i])
        return result
