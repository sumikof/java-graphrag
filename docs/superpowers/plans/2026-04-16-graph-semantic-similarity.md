# Graph Semantic Similarity Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add semantic similarity to the graph by embedding `Table` nodes, enriching `Class` embeddings with Javadoc, exposing a node-to-node similarity API, and surfacing it via `query --similar-to NODE_ID`.

**Architecture:** Follow the existing "surgical" pattern used for the other 5 embedded node types (Method/Class/Column/Document/Variable). No new modules. Each of the 4 tasks is independent (Task 4 depends only on Task 3) and committed separately.

**Tech Stack:** Python 3, Neo4j 5.x Vector Index (cosine, 1536 dims), `openai` embeddings (`text-embedding-3-small`), tree-sitter-java, pytest + unittest.mock.

**Spec:** `docs/superpowers/specs/2026-04-16-graph-semantic-similarity-design.md`

**Run tests with:** `PYTHONPATH=. .venv/bin/python3 -m pytest tests/ -v`

---

## Task 1: Table node embedding

**Goal:** Table nodes get embedded on ingestion and are searchable via the vector index, so `python graphrag.py query "店"` can return Table results.

**Files:**
- Modify: `graph/schema_setup.py:24-30` (add Table to `_VECTOR_INDEXES`)
- Modify: `pipeline/ingestion_pipeline.py:141-146` (embed Tables before upsert)
- Modify: `pipeline/ingestion_pipeline.py:191-198` (add `_table_text` method)
- Modify: `query_engine/semantic_search.py:21-27` (add Table to `INDEX_MAP`)
- Modify: `graphrag.py:357-359` (add `"Table"` to `--types` choices)
- Test: `tests/unit/test_schema_setup.py` (add Table vector index test)
- Test: `tests/unit/test_ingestion_pipeline.py` (add `_table_text` tests + embed-for-tables test)
- Test: `tests/unit/test_semantic_search.py` (add Table index routing test)
- Test: `tests/unit/test_graphrag_cli.py` (add `--types Table` acceptance test)

---

- [ ] **Step 1: Write failing test — schema creates Table vector index**

Add to `tests/unit/test_schema_setup.py` (after `test_setup_schema_creates_method_vector_index` at line 56):

```python
def test_setup_schema_creates_table_vector_index():
    """setup_schema creates a vector index for Table.embedding."""
    mock_driver, mock_session = make_mock_driver()
    setup_schema(mock_driver, embedding_dimensions=1536)
    executed = [c.args[0] for c in mock_session.run.call_args_list]
    assert any(
        "Table" in q and "embedding" in q and "VECTOR INDEX" in q
        for q in executed
    ), "Expected a VECTOR INDEX query referencing Table.embedding"
```

- [ ] **Step 2: Run test, verify it fails**

```
PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_schema_setup.py::test_setup_schema_creates_table_vector_index -v
```
Expected: FAIL (no Table vector index query is emitted yet).

- [ ] **Step 3: Add Table to `_VECTOR_INDEXES`**

In `graph/schema_setup.py`, change the list (current lines 24-30) to:

```python
# Vector indexes: (label, property)
_VECTOR_INDEXES = [
    ("Method", "embedding"),
    ("Column", "embedding"),
    ("Document", "embedding"),
    ("Variable", "embedding"),
    ("Class", "embedding"),
    ("Table", "embedding"),
]
```

- [ ] **Step 4: Run test, verify it passes**

```
PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_schema_setup.py -v
```
Expected: all tests PASS.

- [ ] **Step 5: Write failing tests — `_table_text` method**

Add to `tests/unit/test_ingestion_pipeline.py` inside `class TestTextFunctions` (right after `test_column_text_includes_comment_when_present` around line 525):

```python
    def test_table_text_includes_physical_name(self):
        node = make_table_node(0)
        text = self.pipeline._table_text(node)
        assert "TABLE_0" in text

    def test_table_text_includes_logical_name_when_present(self):
        node = make_table_node(0)
        node.logical_name = "商品マスタ"
        text = self.pipeline._table_text(node)
        assert "TABLE_0" in text
        assert "商品マスタ" in text

    def test_table_text_includes_comment_when_present(self):
        node = make_table_node(0)
        node.comment = "Primary product table"
        text = self.pipeline._table_text(node)
        assert "TABLE_0" in text
        assert "Primary product table" in text

    def test_table_text_omits_empty_optionals(self):
        node = make_table_node(0)
        # No logical_name, no comment
        text = self.pipeline._table_text(node)
        assert text.strip() == "TABLE_0"
```

- [ ] **Step 6: Run tests, verify they fail**

```
PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_ingestion_pipeline.py::TestTextFunctions -v
```
Expected: the four new tests FAIL with `AttributeError: ... has no attribute '_table_text'`.

- [ ] **Step 7: Add `_table_text` to `IngestionPipeline`**

In `pipeline/ingestion_pipeline.py`, insert a new method right after `_column_text` (around line 198, immediately before `_document_text`):

```python
    def _table_text(self, node) -> str:
        """Text for embedding a TableNode: "{physical_name} {logical_name or ''} {comment or ''}" """
        parts = [node.physical_name]
        if node.logical_name:
            parts.append(node.logical_name)
        if node.comment:
            parts.append(node.comment)
        return " ".join(p for p in parts if p)
```

- [ ] **Step 8: Run tests, verify they pass**

```
PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_ingestion_pipeline.py::TestTextFunctions -v
```
Expected: all tests PASS.

- [ ] **Step 9: Write failing test — tables get embedded during run()**

Add to `tests/unit/test_ingestion_pipeline.py` inside `class TestEmbedding` (after `test_embed_nodes_called_for_documents` around line 427):

```python
    def test_embed_nodes_called_for_tables(self, tmp_path):
        sql_file = tmp_path / "schema.sql"
        sql_file.write_text("CREATE TABLE TEST (ID INT NOT NULL);")

        config = IngestionConfig(ddl_dir=str(tmp_path))
        builder = make_mock_builder()
        embedder = MagicMock()
        embedder.embed_batch = MagicMock(return_value=[[0.1]])
        pipeline = make_pipeline(config, builder=builder, embedder=embedder)

        ddl_result = MagicMock()
        ddl_result.tables = [make_table_node(0)]
        ddl_result.columns = []
        ddl_result.edges = []

        with patch("pipeline.ingestion_pipeline.DDLAnalyzer") as MockDDL:
            MockDDL.return_value.analyze_file.return_value = ddl_result
            pipeline.run()

        # embed_batch should have been called with the Table's text
        texts_called = [c.args[0] for c in embedder.embed_batch.call_args_list]
        assert any(
            any("TABLE_0" in t for t in call_texts)
            for call_texts in texts_called
        ), "Expected embed_batch to be called with Table text"
```

- [ ] **Step 10: Run test, verify it fails**

```
PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_ingestion_pipeline.py::TestEmbedding::test_embed_nodes_called_for_tables -v
```
Expected: FAIL (tables currently aren't embedded).

- [ ] **Step 11: Embed tables in `run()`**

In `pipeline/ingestion_pipeline.py`, change the Table block (current lines 141-142):

```python
        if all_tables:
            self._builder.batch_upsert_nodes(all_tables, "Table")
```

to:

```python
        if all_tables:
            self._embed_nodes(all_tables, self._table_text)
            self._builder.batch_upsert_nodes(all_tables, "Table")
```

- [ ] **Step 12: Run test, verify it passes**

```
PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_ingestion_pipeline.py::TestEmbedding -v
```
Expected: PASS.

- [ ] **Step 13: Write failing test — SemanticSearch routes Table queries to the right index**

Add to `tests/unit/test_semantic_search.py` (after `test_search_uses_correct_index_for_document` around line 61):

```python
def test_search_uses_correct_index_for_table(searcher, mock_client, mock_embedder):
    mock_client.run_query.return_value = []
    searcher.search("test", node_types=["Table"])
    call_args = mock_client.run_query.call_args
    cypher = call_args[0][0]
    assert "vector_table_embedding" in cypher
```

- [ ] **Step 14: Run test, verify it fails**

```
PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_semantic_search.py::test_search_uses_correct_index_for_table -v
```
Expected: FAIL with `ValueError: Unknown node_type 'Table'`.

- [ ] **Step 15: Add Table to `INDEX_MAP`**

In `query_engine/semantic_search.py`, change the `INDEX_MAP` (current lines 21-27):

```python
    INDEX_MAP = {
        "Method": "vector_method_embedding",
        "Document": "vector_document_embedding",
        "Column": "vector_column_embedding",
        "Variable": "vector_variable_embedding",
        "Class": "vector_class_embedding",
        "Table": "vector_table_embedding",
    }
```

- [ ] **Step 16: Run tests, verify they pass**

```
PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_semantic_search.py -v
```
Expected: all tests PASS.

- [ ] **Step 17: Write failing test — CLI accepts `--types Table`**

Add to `tests/unit/test_graphrag_cli.py` at the end of the file (outside existing classes):

```python
class TestQueryTypes:
    def test_query_accepts_table_type(self, parser):
        args = parser.parse_args(["query", "店", "--types", "Table"])
        assert args.types == ["Table"]

    def test_query_accepts_multiple_types_including_table(self, parser):
        args = parser.parse_args(
            ["query", "店", "--types", "Method", "Table", "Column"]
        )
        assert args.types == ["Method", "Table", "Column"]
```

- [ ] **Step 18: Run tests, verify they fail**

```
PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_graphrag_cli.py::TestQueryTypes -v
```
Expected: FAIL (argparse rejects `Table` as an invalid choice, exits 2).

- [ ] **Step 19: Add Table to `--types` choices**

In `graphrag.py`, change the `--types` arg (current lines 357-359):

```python
    p_query.add_argument("--types", nargs="+", metavar="TYPE",
        choices=["Method", "Document", "Column", "Variable", "Class", "Table"],
        help="検索対象のノード種別（指定しない場合は全種別）")
```

- [ ] **Step 20: Run tests, verify they pass**

```
PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_graphrag_cli.py::TestQueryTypes -v
```
Expected: PASS.

- [ ] **Step 21: Run the full test suite to confirm no regressions**

```
PYTHONPATH=. .venv/bin/python3 -m pytest tests/ -v
```
Expected: all tests PASS.

- [ ] **Step 22: Commit Task 1**

```bash
git add graph/schema_setup.py pipeline/ingestion_pipeline.py query_engine/semantic_search.py graphrag.py tests/unit/test_schema_setup.py tests/unit/test_ingestion_pipeline.py tests/unit/test_semantic_search.py tests/unit/test_graphrag_cli.py
git commit -m "$(cat <<'EOF'
feat(graph): embed Table nodes and expose via vector search

Adds Table to _VECTOR_INDEXES (schema_setup), embeds tables during
ingestion using physical_name + logical_name + comment, registers
Table in SemanticSearch.INDEX_MAP, and extends CLI --types choices
so "店"/"branch" queries surface Table results.

Co-Authored-By: Claude Opus 4.6 <noreply@anthropic.com>
EOF
)"
```

---

## Task 2: Include class Javadoc in embeddings

**Goal:** Preserve class-level Javadoc when embedding `ClassNode`s so multilingual docstrings (日本語 Javadoc) contribute to similarity.

**Key observation:** `TreeSitterAnalyzer._extract_javadoc(node, source)` already exists (see `analyzers/treesitter_analyzer.py:262-276`) and is generic — it walks `node.prev_sibling` and returns raw `/** ... */` text. It is currently invoked only for methods. Task 2 just wires it into class extraction and plumbs the value through.

**Files:**
- Modify: `graph/models.py:30-39` (add `javadoc` field to `ClassNode`)
- Modify: `analyzers/treesitter_analyzer.py:94-119` (call `_extract_javadoc` for each class)
- Modify: `pipeline/ingestion_pipeline.py:173-178` (append `node.javadoc` to `_class_text`)
- Test: `tests/unit/test_treesitter_analyzer.py` (add class javadoc extraction tests)
- Test: `tests/unit/test_ingestion_pipeline.py` (add `_class_text` Javadoc test)

---

- [ ] **Step 1: Write failing test — `_class_text` includes Javadoc**

Add to `tests/unit/test_ingestion_pipeline.py` inside `class TestTextFunctions` (right after `test_class_text_includes_annotations` around line 491):

```python
    def test_class_text_includes_javadoc(self):
        node = make_class_node(0)
        node.javadoc = "/** ユーザー管理クラス */"
        text = self.pipeline._class_text(node)
        assert "ユーザー管理クラス" in text

    def test_class_text_without_javadoc_still_works(self):
        node = make_class_node(0)
        # node.javadoc stays None
        text = self.pipeline._class_text(node)
        assert "Class0" in text
        assert "com.example" in text
```

- [ ] **Step 2: Run test, verify the Japanese javadoc test fails**

```
PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_ingestion_pipeline.py::TestTextFunctions::test_class_text_includes_javadoc -v
```
Expected: FAIL — either with `AttributeError: 'ClassNode' object has no attribute 'javadoc'` (if model not yet updated) or with `assert "ユーザー管理クラス" in text` failing (if the text fn doesn't include it).

- [ ] **Step 3: Add `javadoc` field to `ClassNode`**

In `graph/models.py`, change `ClassNode` (current lines 30-39):

```python
class ClassNode(GraphNode):
    name: str
    qualified_name: str
    type: str  # "class" | "interface" | "abstract_class" | "enum"
    file_path: str
    package: str
    annotations: list[str] = []
    implements: list[str] = []
    extends: Optional[str] = None
    source_hash: Optional[str] = None
    javadoc: Optional[str] = None
```

- [ ] **Step 4: Update `_class_text` to include Javadoc**

In `pipeline/ingestion_pipeline.py`, change `_class_text` (current lines 173-178):

```python
    def _class_text(self, node) -> str:
        """Text for embedding a ClassNode: "{name} {package} {annotations} {javadoc}" """
        parts = [node.name, node.package]
        if node.annotations:
            parts.append(" ".join(node.annotations))
        if node.javadoc:
            parts.append(node.javadoc)
        return " ".join(p for p in parts if p)
```

- [ ] **Step 5: Run tests, verify they pass**

```
PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_ingestion_pipeline.py::TestTextFunctions -v
```
Expected: all tests PASS (including the new two and the existing 12+).

- [ ] **Step 6: Write failing test — TreeSitterAnalyzer extracts class Javadoc**

The existing `JAVA_SOURCE` fixture (in `tests/unit/test_treesitter_analyzer.py` around lines 12-33) already has `/** User service class */` before `public class UserService {`. Reuse it.

Add to `tests/unit/test_treesitter_analyzer.py` (place after the existing `test_javadoc_extracted` for methods around line 121):

```python
def test_class_javadoc_extracted(analyzer, java_file):
    result = analyzer.analyze_file(java_file)
    user_service = next(c for c in result.classes if c.name == "UserService")
    assert user_service.javadoc is not None
    assert "User service class" in user_service.javadoc


def test_class_javadoc_none_when_absent(analyzer, tmp_path):
    """A class with no preceding /** ... */ block comment has javadoc=None."""
    src = (
        "package com.example;\n"
        "public class NoDocClass {}\n"
    )
    f = tmp_path / "NoDocClass.java"
    f.write_text(src, encoding="utf-8")
    result = analyzer.analyze_file(f)
    no_doc = next(c for c in result.classes if c.name == "NoDocClass")
    assert no_doc.javadoc is None


def test_class_javadoc_ignores_plain_block_comment(analyzer, tmp_path):
    """A /* ... */ (non-Javadoc) comment before a class must not be captured."""
    src = (
        "package com.example;\n"
        "/* just a note, not javadoc */\n"
        "public class PlainCommentClass {}\n"
    )
    f = tmp_path / "PlainCommentClass.java"
    f.write_text(src, encoding="utf-8")
    result = analyzer.analyze_file(f)
    cls = next(c for c in result.classes if c.name == "PlainCommentClass")
    assert cls.javadoc is None
```

- [ ] **Step 7: Run tests, verify they fail**

```
PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_treesitter_analyzer.py::test_class_javadoc_extracted tests/unit/test_treesitter_analyzer.py::test_class_javadoc_none_when_absent tests/unit/test_treesitter_analyzer.py::test_class_javadoc_ignores_plain_block_comment -v
```
Expected: `test_class_javadoc_extracted` FAILs (javadoc stays `None` because `_extract_javadoc` is not called for classes). The other two pass incidentally but will also validate negative cases once the production change lands.

- [ ] **Step 8: Call `_extract_javadoc` inside `_extract_classes`**

In `analyzers/treesitter_analyzer.py`, change `_extract_classes` (current lines 77-121). Right before the `results.append(ClassNode(...))` call (around line 108), compute javadoc, and pass it through:

```python
            annotations = self._extract_annotations_from_node(node, source)
            javadoc = self._extract_javadoc(node, source)
            class_id = f"{package}.{name}" if package else name

            results.append(
                ClassNode(
                    id=class_id,
                    name=name,
                    qualified_name=class_id,
                    type=raw_type,
                    file_path=file_path,
                    package=package,
                    annotations=annotations,
                    source_hash=source_hash,
                    javadoc=javadoc,
                )
            )
```

- [ ] **Step 9: Run tree-sitter tests, verify they pass**

```
PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_treesitter_analyzer.py -v
```
Expected: all tests PASS.

- [ ] **Step 10: Run full suite to confirm no regressions**

```
PYTHONPATH=. .venv/bin/python3 -m pytest tests/ -v
```
Expected: all tests PASS.

- [ ] **Step 11: Commit Task 2**

```bash
git add graph/models.py analyzers/treesitter_analyzer.py pipeline/ingestion_pipeline.py tests/unit/test_ingestion_pipeline.py tests/unit/test_treesitter_analyzer.py
git commit -m "$(cat <<'EOF'
feat(analyzers): include class Javadoc in ClassNode and embeddings

ClassNode gains an optional javadoc field populated by
TreeSitterAnalyzer via the existing _extract_javadoc helper, and
_class_text now appends javadoc text so Japanese class-level
docstrings contribute to semantic similarity.

Co-Authored-By: Claude Opus 4.6 <noreply@anthropic.com>
EOF
)"
```

---

## Task 3: `SemanticSearch.find_similar_nodes` API

**Goal:** Add a node-to-node similarity method that returns same-label nodes ranked by cosine distance, excluding the query node itself. This is the engine behind `--similar-to`.

**Files:**
- Modify: `query_engine/semantic_search.py` (append new method after `search`)
- Test: `tests/unit/test_semantic_search.py` (add `TestFindSimilarNodes` class)

---

- [ ] **Step 1: Write failing tests — `find_similar_nodes`**

Add to `tests/unit/test_semantic_search.py` at the end of the file:

```python
class TestFindSimilarNodes:
    def _make_side_effect(self, *, label="Table", embedding=None, results=None):
        """Build a side_effect that responds to:
          - label/embedding fetch (MATCH (n {id: $id}))
          - vector index query (CALL db.index.vector.queryNodes)
        """
        if embedding is None:
            embedding = [0.1, 0.2, 0.3]
        if results is None:
            results = []

        def side_effect(query, params):
            if "MATCH" in query and "labels(n)" in query:
                return [{"label": label, "embedding": embedding}]
            if "db.index.vector.queryNodes" in query:
                return results
            return []

        return side_effect

    def test_returns_same_label_similar_nodes(self, mock_client, mock_embedder):
        searcher = SemanticSearch(mock_client, mock_embedder)
        mock_client.run_query.side_effect = self._make_side_effect(
            label="Table",
            embedding=[0.1, 0.2, 0.3],
            results=[
                {"node_id": "BRANCH_MST", "score": 0.91,
                 "node_type": "Table", "props": {"physical_name": "BRANCH_MST"}},
                {"node_id": "STORE_MST", "score": 0.88,
                 "node_type": "Table", "props": {"physical_name": "STORE_MST"}},
            ],
        )

        results = searcher.find_similar_nodes("SHOP_MST", top_k=2)

        assert len(results) == 2
        assert results[0].node_id == "BRANCH_MST"
        assert results[0].score == 0.91
        assert results[0].node_type == "Table"
        assert isinstance(results[0], SearchResult)

    def test_uses_index_for_query_label(self, mock_client, mock_embedder):
        searcher = SemanticSearch(mock_client, mock_embedder)
        mock_client.run_query.side_effect = self._make_side_effect(label="Method")

        searcher.find_similar_nodes("com.example.A#foo()")

        vector_calls = [
            c for c in mock_client.run_query.call_args_list
            if "db.index.vector.queryNodes" in c.args[0]
        ]
        assert len(vector_calls) == 1
        assert "vector_method_embedding" in vector_calls[0].args[0]

    def test_excludes_query_node(self, mock_client, mock_embedder):
        searcher = SemanticSearch(mock_client, mock_embedder)
        mock_client.run_query.side_effect = self._make_side_effect(label="Table")

        searcher.find_similar_nodes("SHOP_MST", top_k=5)

        vector_calls = [
            c for c in mock_client.run_query.call_args_list
            if "db.index.vector.queryNodes" in c.args[0]
        ]
        cypher = vector_calls[0].args[0]
        assert "node.id <> $node_id" in cypher
        params = vector_calls[0].args[1]
        assert params["node_id"] == "SHOP_MST"

    def test_fetches_top_k_plus_one_from_index(self, mock_client, mock_embedder):
        searcher = SemanticSearch(mock_client, mock_embedder)
        mock_client.run_query.side_effect = self._make_side_effect(label="Table")

        searcher.find_similar_nodes("SHOP_MST", top_k=7)

        vector_calls = [
            c for c in mock_client.run_query.call_args_list
            if "db.index.vector.queryNodes" in c.args[0]
        ]
        params = vector_calls[0].args[1]
        assert params["k_plus_one"] == 8
        assert params["top_k"] == 7

    def test_raises_when_node_not_found(self, mock_client, mock_embedder):
        searcher = SemanticSearch(mock_client, mock_embedder)

        def side_effect(query, params):
            if "MATCH" in query and "labels(n)" in query:
                return []
            return []

        mock_client.run_query.side_effect = side_effect

        with pytest.raises(ValueError, match="Node not found"):
            searcher.find_similar_nodes("MISSING_ID")

    def test_raises_when_label_not_indexed(self, mock_client, mock_embedder):
        searcher = SemanticSearch(mock_client, mock_embedder)
        mock_client.run_query.side_effect = self._make_side_effect(
            label="DomainConcept", embedding=[0.1, 0.2],
        )

        with pytest.raises(ValueError, match="not indexed"):
            searcher.find_similar_nodes("concept-user-account")

    def test_raises_when_node_has_no_embedding(self, mock_client, mock_embedder):
        searcher = SemanticSearch(mock_client, mock_embedder)
        mock_client.run_query.side_effect = self._make_side_effect(
            label="Table", embedding=None,
        )

        with pytest.raises(ValueError, match="has no embedding"):
            searcher.find_similar_nodes("SHOP_MST")

    def test_results_sorted_by_score_desc(self, mock_client, mock_embedder):
        searcher = SemanticSearch(mock_client, mock_embedder)
        mock_client.run_query.side_effect = self._make_side_effect(
            label="Table",
            results=[
                {"node_id": "A", "score": 0.70, "node_type": "Table", "props": {}},
                {"node_id": "B", "score": 0.95, "node_type": "Table", "props": {}},
                {"node_id": "C", "score": 0.80, "node_type": "Table", "props": {}},
            ],
        )

        results = searcher.find_similar_nodes("SHOP_MST", top_k=3)

        assert [r.node_id for r in results] == ["B", "C", "A"]
```

- [ ] **Step 2: Run tests, verify they fail**

```
PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_semantic_search.py::TestFindSimilarNodes -v
```
Expected: all tests FAIL with `AttributeError: 'SemanticSearch' object has no attribute 'find_similar_nodes'`.

- [ ] **Step 3: Implement `find_similar_nodes`**

In `query_engine/semantic_search.py`, append a new method to the `SemanticSearch` class (after the existing `search` method, before end of file):

```python
    def find_similar_nodes(
        self,
        node_id: str,
        top_k: int = 10,
    ) -> list[SearchResult]:
        """
        Return the top_k most similar nodes to the node identified by node_id.

        Searches only within the same label as the query node (cross-type
        similarity is not supported). The query node itself is excluded from
        the returned results. Results are sorted by score descending.

        Raises:
            ValueError: if the node is not found, if its label is not in
                        INDEX_MAP, or if it has no stored embedding.
        """
        # 1. Fetch the source node's label + embedding
        rows = self._client.run_query(
            "MATCH (n {id: $id}) "
            "RETURN labels(n)[0] AS label, n.embedding AS embedding",
            {"id": node_id},
        )
        if not rows:
            raise ValueError(f"Node not found: {node_id}")
        label = rows[0]["label"]
        embedding = rows[0]["embedding"]
        if label not in self.INDEX_MAP:
            raise ValueError(
                f"Label '{label}' is not indexed. Valid: {list(self.INDEX_MAP)}"
            )
        if not embedding:
            raise ValueError(f"Node '{node_id}' has no embedding")

        # 2. Query the vector index, fetching one extra to allow self-exclusion
        index_name = self.INDEX_MAP[label]
        cypher = (
            f"CALL db.index.vector.queryNodes('{index_name}', $k_plus_one, $embedding) "
            "YIELD node, score "
            "WHERE node.id <> $node_id "
            "RETURN node.id AS node_id, score, labels(node)[0] AS node_type, "
            "properties(node) AS props "
            "LIMIT $top_k"
        )
        rows = self._client.run_query(
            cypher,
            {
                "k_plus_one": top_k + 1,
                "embedding": embedding,
                "node_id": node_id,
                "top_k": top_k,
            },
        )
        results = [
            SearchResult(
                node_id=row["node_id"],
                node_type=row["node_type"],
                score=row["score"],
                properties=row.get("props", {}),
            )
            for row in rows
        ]
        results.sort(key=lambda r: r.score, reverse=True)
        return results
```

- [ ] **Step 4: Run tests, verify they pass**

```
PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_semantic_search.py -v
```
Expected: all tests PASS (existing + 8 new).

- [ ] **Step 5: Run full suite to confirm no regressions**

```
PYTHONPATH=. .venv/bin/python3 -m pytest tests/ -v
```
Expected: all tests PASS.

- [ ] **Step 6: Commit Task 3**

```bash
git add query_engine/semantic_search.py tests/unit/test_semantic_search.py
git commit -m "$(cat <<'EOF'
feat(query): add SemanticSearch.find_similar_nodes for node-to-node similarity

New method takes a node_id, fetches its stored embedding and label,
then queries the matching vector index to return top_k same-label
nodes ranked by cosine similarity (self excluded). Raises ValueError
on missing node, un-indexed label, or absent embedding.

Co-Authored-By: Claude Opus 4.6 <noreply@anthropic.com>
EOF
)"
```

---

## Task 4: CLI `query --similar-to NODE_ID`

**Goal:** Expose `find_similar_nodes` through the CLI. `question` becomes optional; `question` and `--similar-to` are mutually exclusive.

**Depends on:** Task 3.

**Files:**
- Modify: `graphrag.py` (parser: `question` → `nargs="?"`, add `--similar-to`; `cmd_query` → exclusivity check + branch)
- Test: `tests/unit/test_graphrag_cli.py` (add `TestQuerySimilarTo` class)

---

- [ ] **Step 1: Write failing tests — parser accepts `--similar-to` and optional question**

Add to `tests/unit/test_graphrag_cli.py` at the end of the file:

```python
class TestQuerySimilarTo:
    def test_parser_accepts_similar_to(self, parser):
        args = parser.parse_args(["query", "--similar-to", "SHOP_MST"])
        assert args.similar_to == "SHOP_MST"
        assert args.question is None

    def test_parser_allows_no_positional(self, parser):
        args = parser.parse_args(["query", "--similar-to", "X"])
        assert args.question is None

    def test_parser_still_accepts_plain_question(self, parser):
        args = parser.parse_args(["query", "認証処理の影響範囲"])
        assert args.question == "認証処理の影響範囲"
        assert args.similar_to is None

    def test_parser_accepts_question_and_similar_to_simultaneously(self, parser):
        """Parser-level: both allowed. cmd_query enforces exclusivity at runtime."""
        args = parser.parse_args(["query", "foo", "--similar-to", "X"])
        assert args.question == "foo"
        assert args.similar_to == "X"
```

- [ ] **Step 2: Run tests, verify they fail**

```
PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_graphrag_cli.py::TestQuerySimilarTo -v
```
Expected: `test_parser_accepts_similar_to`, `test_parser_allows_no_positional`, and the combined test FAIL (argparse either rejects `--similar-to` as unknown or requires `question`).

- [ ] **Step 3: Update the parser**

In `graphrag.py`, change the `query` subparser args (current lines 352-363). Replace the `p_query.add_argument("question", ...)` line with:

```python
    p_query.add_argument("question", nargs="?", default=None,
        help="調査したい内容を自然言語で入力してください "
             "(--similar-to と排他)")
```

And add a new argument right after the `question` line:

```python
    p_query.add_argument("--similar-to", metavar="NODE_ID",
        dest="similar_to", default=None,
        help="指定ノードに類似する同一ラベルのノードを検索します "
             "(question と排他、--types は無視)")
```

- [ ] **Step 4: Run parser tests, verify they pass**

```
PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_graphrag_cli.py::TestQuerySimilarTo -v
```
Expected: all 4 tests PASS.

- [ ] **Step 5: Write failing tests — `cmd_query` exclusivity and routing**

Append to the `TestQuerySimilarTo` class in `tests/unit/test_graphrag_cli.py`:

```python
    def test_cmd_query_errors_when_both_missing(self, parser, capsys):
        from graphrag import cmd_query
        args = parser.parse_args(["query"])
        with pytest.raises(SystemExit) as exc:
            cmd_query(args)
        assert exc.value.code == 1
        err = capsys.readouterr().err
        assert "question" in err and "similar-to" in err

    def test_cmd_query_errors_when_both_given(self, parser, capsys):
        from graphrag import cmd_query
        args = parser.parse_args(["query", "foo", "--similar-to", "X"])
        with pytest.raises(SystemExit) as exc:
            cmd_query(args)
        assert exc.value.code == 1
        err = capsys.readouterr().err
        assert "同時に指定" in err

    def test_cmd_query_routes_to_find_similar_nodes(self, parser, monkeypatch):
        from graphrag import cmd_query
        from unittest.mock import MagicMock

        fake_searcher = MagicMock()
        fake_searcher.find_similar_nodes.return_value = []
        fake_searcher.search = MagicMock()

        fake_traversal = MagicMock()
        fake_traversal.get_related_documents.return_value = []
        fake_traversal.get_related_tables.return_value = []

        # Neo4jClient is used as a context manager inside cmd_query
        fake_client = MagicMock()
        fake_client.__enter__ = MagicMock(return_value=fake_client)
        fake_client.__exit__ = MagicMock(return_value=False)

        monkeypatch.setattr("graph.neo4j_client.Neo4jClient",
                            lambda *a, **k: fake_client)
        monkeypatch.setattr("query_engine.semantic_search.SemanticSearch",
                            lambda *a, **k: fake_searcher)
        monkeypatch.setattr("query_engine.graph_traversal.GraphTraversal",
                            lambda *a, **k: fake_traversal)
        # Embedding service init calls openai.OpenAI; stub it out.
        monkeypatch.setattr("embedder.embedding_service.OpenAI",
                            lambda *a, **k: MagicMock())

        args = parser.parse_args([
            "query", "--similar-to", "SHOP_MST", "--no-llm", "--top-k", "3",
        ])
        cmd_query(args)

        fake_searcher.find_similar_nodes.assert_called_once_with(
            "SHOP_MST", top_k=3,
        )
        fake_searcher.search.assert_not_called()

    def test_cmd_query_routes_to_search_for_question(self, parser, monkeypatch):
        from graphrag import cmd_query
        from unittest.mock import MagicMock

        fake_searcher = MagicMock()
        fake_searcher.search.return_value = []
        fake_searcher.find_similar_nodes = MagicMock()

        fake_traversal = MagicMock()
        fake_traversal.get_related_documents.return_value = []
        fake_traversal.get_related_tables.return_value = []

        fake_client = MagicMock()
        fake_client.__enter__ = MagicMock(return_value=fake_client)
        fake_client.__exit__ = MagicMock(return_value=False)

        monkeypatch.setattr("graph.neo4j_client.Neo4jClient",
                            lambda *a, **k: fake_client)
        monkeypatch.setattr("query_engine.semantic_search.SemanticSearch",
                            lambda *a, **k: fake_searcher)
        monkeypatch.setattr("query_engine.graph_traversal.GraphTraversal",
                            lambda *a, **k: fake_traversal)
        monkeypatch.setattr("embedder.embedding_service.OpenAI",
                            lambda *a, **k: MagicMock())

        args = parser.parse_args(["query", "認証処理", "--no-llm"])
        cmd_query(args)

        fake_searcher.search.assert_called_once()
        fake_searcher.find_similar_nodes.assert_not_called()

    def test_cmd_query_surfaces_value_error_from_find_similar(
        self, parser, monkeypatch, capsys,
    ):
        from graphrag import cmd_query
        from unittest.mock import MagicMock

        fake_searcher = MagicMock()
        fake_searcher.find_similar_nodes.side_effect = ValueError(
            "Node not found: MISSING"
        )

        fake_client = MagicMock()
        fake_client.__enter__ = MagicMock(return_value=fake_client)
        fake_client.__exit__ = MagicMock(return_value=False)

        monkeypatch.setattr("graph.neo4j_client.Neo4jClient",
                            lambda *a, **k: fake_client)
        monkeypatch.setattr("query_engine.semantic_search.SemanticSearch",
                            lambda *a, **k: fake_searcher)
        monkeypatch.setattr("embedder.embedding_service.OpenAI",
                            lambda *a, **k: MagicMock())

        args = parser.parse_args(["query", "--similar-to", "MISSING"])
        with pytest.raises(SystemExit) as exc:
            cmd_query(args)
        assert exc.value.code == 1
        err = capsys.readouterr().err
        assert "Node not found" in err or "MISSING" in err
```

- [ ] **Step 6: Run tests, verify they fail**

```
PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_graphrag_cli.py::TestQuerySimilarTo -v
```
Expected: the 5 new `cmd_query` tests FAIL (exclusivity not enforced, routing not implemented).

- [ ] **Step 7: Update `cmd_query`**

In `graphrag.py`, modify `cmd_query` (current lines 139-240). Two changes:

**7a. At the top of the function**, right after the `def cmd_query(args: argparse.Namespace) -> None:` signature and its block-local imports (current lines 140-145), add the exclusivity validation *before* loading settings:

```python
def cmd_query(args: argparse.Namespace) -> None:
    # 排他検証 (IO・設定読み込みより先に行う)
    if args.question is None and args.similar_to is None:
        print(
            "エラー: question または --similar-to のいずれかを指定してください",
            file=sys.stderr,
        )
        sys.exit(1)
    if args.question is not None and args.similar_to is not None:
        print(
            "エラー: question と --similar-to は同時に指定できません",
            file=sys.stderr,
        )
        sys.exit(1)

    from config.settings import get_settings
    from embedder.embedding_service import EmbeddingService
    from graph.neo4j_client import Neo4jClient
    from query_engine.graph_traversal import GraphTraversal
    from query_engine.llm_reporter import LLMReporter
    from query_engine.semantic_search import SemanticSearch
```

**7b. Replace the seed-search block** (current lines 158-170, inside `with Neo4jClient(...) as client:`). Change:

```python
            # 1. セマンティック検索
            searcher = SemanticSearch(client, embedding_service)
            seed_results = searcher.search(
                args.question,
                node_types=args.types,
                top_k=args.top_k,
            )

            seed_node_ids = [r.node_id for r in seed_results]
            seed_nodes_dicts = [
                {"id": r.node_id, "type": r.node_type, "score": round(r.score, 4)}
                for r in seed_results
            ]
```

to:

```python
            # 1. セマンティック検索 or ノード類似検索
            searcher = SemanticSearch(client, embedding_service)
            if args.similar_to is not None:
                try:
                    seed_results = searcher.find_similar_nodes(
                        args.similar_to, top_k=args.top_k,
                    )
                except ValueError as ve:
                    print(f"エラー: {ve}", file=sys.stderr)
                    sys.exit(1)
            else:
                seed_results = searcher.search(
                    args.question,
                    node_types=args.types,
                    top_k=args.top_k,
                )

            seed_node_ids = [r.node_id for r in seed_results]
            seed_nodes_dicts = [
                {"id": r.node_id, "type": r.node_type, "score": round(r.score, 4)}
                for r in seed_results
            ]
```

**7c. Update JSON output dict** (current lines 211-223). Change:

```python
    if args.output_json:
        output = {
            "question": args.question,
            "report": report,
            "seed_nodes": seed_nodes_dicts,
            "impacted_nodes": impacted_nodes,
            "related_documents": [
                d.get("d", d) if isinstance(d, dict) else d for d in documents
            ],
            "related_tables": [
                t.get("t", t) if isinstance(t, dict) else t for t in tables
            ],
        }
        print(json.dumps(output, ensure_ascii=False, indent=2))
```

to:

```python
    if args.output_json:
        output = {
            "question": args.question,
            "similar_to": args.similar_to,
            "report": report,
            "seed_nodes": seed_nodes_dicts,
            "impacted_nodes": impacted_nodes,
            "related_documents": [
                d.get("d", d) if isinstance(d, dict) else d for d in documents
            ],
            "related_tables": [
                t.get("t", t) if isinstance(t, dict) else t for t in tables
            ],
        }
        print(json.dumps(output, ensure_ascii=False, indent=2))
```

**7d. Update the terminal header line** (current line 230). Change:

```python
        print(f"セマンティック検索ヒット: {len(seed_results)} 件")
```

to:

```python
        header = "類似ノード" if args.similar_to is not None else "セマンティック検索ヒット"
        print(f"{header}: {len(seed_results)} 件")
```

- [ ] **Step 8: Run CLI tests, verify they pass**

```
PYTHONPATH=. .venv/bin/python3 -m pytest tests/unit/test_graphrag_cli.py::TestQuerySimilarTo -v
```
Expected: all 9 tests in the class PASS.

- [ ] **Step 9: Run full suite to confirm no regressions**

```
PYTHONPATH=. .venv/bin/python3 -m pytest tests/ -v
```
Expected: all tests PASS.

- [ ] **Step 10: Commit Task 4**

```bash
git add graphrag.py tests/unit/test_graphrag_cli.py
git commit -m "$(cat <<'EOF'
feat(cli): add --similar-to flag to query subcommand

query NODE_ID becomes optional, and --similar-to NODE_ID routes
to SemanticSearch.find_similar_nodes. The two are mutually
exclusive (both missing or both given exits 1). JSON output adds
a similar_to field, and the terminal header switches from
"セマンティック検索ヒット" to "類似ノード" in similar-to mode.

Co-Authored-By: Claude Opus 4.6 <noreply@anthropic.com>
EOF
)"
```

---

## Post-Implementation Notes

- `python graphrag.py setup` must be re-run against any existing Neo4j database before Task 1 takes effect in prod. `CREATE ... IF NOT EXISTS` makes this idempotent.
- Existing Table nodes in a prod DB will not have `embedding` populated until the next `ingest` run. `find_similar_nodes` will raise a clear `ValueError("... has no embedding")` for any pre-Task-1 Table.
- `DomainConcept` remains un-indexed by design (spec §1 "スコープ外"); `find_similar_nodes` will cleanly refuse requests for DomainConcept nodes.
