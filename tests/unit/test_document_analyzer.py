"""Unit tests for DocumentAnalyzer."""

import pytest

from analyzers.document_analyzer import DocumentAnalyzer, DocumentAnalysisResult
from graph.models import DocumentNode

SHORT_TEXT = "This is a short document that fits in one chunk."

LONG_TEXT = "\n\n".join(
    [f"Paragraph {i}: " + ("word " * 60).strip() for i in range(10)]
)


@pytest.fixture
def analyzer():
    return DocumentAnalyzer(chunk_size=200, chunk_overlap=50)


@pytest.fixture
def short_result(analyzer):
    return analyzer.analyze_text(
        SHORT_TEXT,
        source_id="doc-001",
        title="Short Doc",
        doc_type="design_doc",
    )


@pytest.fixture
def long_result(analyzer):
    return analyzer.analyze_text(
        LONG_TEXT,
        source_id="doc-002",
        title="Long Doc",
        doc_type="wiki",
        url="https://example.com/doc",
    )


# ---------------------------------------------------------------------------
# Short text (single chunk)
# ---------------------------------------------------------------------------

class TestShortText:
    def test_single_chunk_produced(self, short_result):
        assert len(short_result.chunks) == 1

    def test_chunk_content_matches_input(self, short_result):
        assert SHORT_TEXT in short_result.chunks[0].content

    def test_chunk_id_format(self, short_result):
        assert short_result.chunks[0].id == "doc-001-chunk-0"

    def test_chunk_source_id(self, short_result):
        assert short_result.chunks[0].source_id == "doc-001"

    def test_chunk_title(self, short_result):
        assert short_result.chunks[0].title == "Short Doc"

    def test_chunk_doc_type(self, short_result):
        assert short_result.chunks[0].doc_type == "design_doc"

    def test_chunk_url_is_none(self, short_result):
        assert short_result.chunks[0].url is None

    def test_chunk_index_is_zero(self, short_result):
        assert short_result.chunks[0].chunk_index == 0


# ---------------------------------------------------------------------------
# Long text (multiple chunks)
# ---------------------------------------------------------------------------

class TestLongText:
    def test_multiple_chunks_produced(self, long_result):
        assert len(long_result.chunks) > 1

    def test_chunk_ids_sequential(self, long_result):
        for i, chunk in enumerate(long_result.chunks):
            assert chunk.id == f"doc-002-chunk-{i}"

    def test_chunk_indices_sequential(self, long_result):
        for i, chunk in enumerate(long_result.chunks):
            assert chunk.chunk_index == i

    def test_chunk_source_id(self, long_result):
        for chunk in long_result.chunks:
            assert chunk.source_id == "doc-002"

    def test_chunk_title(self, long_result):
        for chunk in long_result.chunks:
            assert chunk.title == "Long Doc"

    def test_chunk_doc_type(self, long_result):
        for chunk in long_result.chunks:
            assert chunk.doc_type == "wiki"

    def test_chunk_url(self, long_result):
        for chunk in long_result.chunks:
            assert chunk.url == "https://example.com/doc"

    def test_chunks_cover_content(self, long_result):
        # All text from original document should appear somewhere in chunks
        combined = " ".join(c.content for c in long_result.chunks)
        # At least the paragraph labels should be found
        assert "Paragraph 0" in combined
        assert "Paragraph 9" in combined

    def test_no_chunk_dramatically_oversized(self, long_result):
        # With chunk_size=200, no chunk should be more than 3x that
        for chunk in long_result.chunks:
            assert len(chunk.content) <= 600


# ---------------------------------------------------------------------------
# Overlap
# ---------------------------------------------------------------------------

class TestOverlap:
    def test_chunks_have_overlap(self, long_result):
        chunks = long_result.chunks
        if len(chunks) < 2:
            pytest.skip("Need at least 2 chunks to test overlap")
        # The start of chunk[1] should share some content with end of chunk[0]
        overlap_found = False
        for i in range(len(chunks) - 1):
            end_of_prev = chunks[i].content[-50:]
            start_of_next = chunks[i + 1].content[:100]
            if any(word in start_of_next for word in end_of_prev.split() if len(word) > 3):
                overlap_found = True
                break
        assert overlap_found, "No overlap detected between consecutive chunks"


# ---------------------------------------------------------------------------
# Result type
# ---------------------------------------------------------------------------

class TestResultType:
    def test_returns_document_analysis_result(self, short_result):
        assert isinstance(short_result, DocumentAnalysisResult)

    def test_chunks_are_document_nodes(self, short_result):
        for chunk in short_result.chunks:
            assert isinstance(chunk, DocumentNode)


# ---------------------------------------------------------------------------
# Edge cases
# ---------------------------------------------------------------------------

class TestEdgeCases:
    def test_empty_text_produces_no_chunks(self, analyzer):
        result = analyzer.analyze_text("", source_id="x", title="T", doc_type="wiki")
        assert len(result.chunks) == 0

    def test_whitespace_only_produces_no_chunks(self, analyzer):
        result = analyzer.analyze_text("   \n\n  ", source_id="x", title="T", doc_type="wiki")
        assert len(result.chunks) == 0

    def test_default_chunk_size(self):
        a = DocumentAnalyzer()
        assert a._chunk_size == 1000
        assert a._chunk_overlap == 200
