"""Unit tests for DDLAnalyzer."""

import pytest

from analyzers.ddl_analyzer import DDLAnalyzer, DDLAnalysisResult
from graph.models import TableNode, ColumnNode, GraphEdge

DDL_TEXT = """
CREATE TABLE USER_MST (
    USER_ID VARCHAR(50) NOT NULL,
    USER_NAME VARCHAR(100),
    CREATED_AT TIMESTAMP NOT NULL
);

CREATE TABLE ORDER_TBL (
    ORDER_ID INTEGER NOT NULL,
    USER_ID VARCHAR(50) NOT NULL,
    AMOUNT DECIMAL(15,2)
);
"""


@pytest.fixture
def analyzer():
    return DDLAnalyzer()


@pytest.fixture
def result(analyzer):
    return analyzer.analyze(DDL_TEXT)


# ---------------------------------------------------------------------------
# Table extraction
# ---------------------------------------------------------------------------

class TestTableExtraction:
    def test_extracts_two_tables(self, result):
        assert len(result.tables) == 2

    def test_table_physical_names(self, result):
        names = {t.physical_name for t in result.tables}
        assert names == {"USER_MST", "ORDER_TBL"}

    def test_table_ids_without_schema(self, result):
        ids = {t.id for t in result.tables}
        assert ids == {"USER_MST", "ORDER_TBL"}

    def test_table_schema_name_is_none_by_default(self, result):
        for table in result.tables:
            assert table.schema_name is None

    def test_table_logical_name_is_none(self, result):
        for table in result.tables:
            assert table.logical_name is None


# ---------------------------------------------------------------------------
# Column extraction
# ---------------------------------------------------------------------------

class TestColumnExtraction:
    def test_user_mst_has_three_columns(self, result):
        user_cols = [c for c in result.columns if c.id.startswith("USER_MST.")]
        assert len(user_cols) == 3

    def test_order_tbl_has_three_columns(self, result):
        order_cols = [c for c in result.columns if c.id.startswith("ORDER_TBL.")]
        assert len(order_cols) == 3

    def test_column_ids(self, result):
        ids = {c.id for c in result.columns}
        assert "USER_MST.USER_ID" in ids
        assert "USER_MST.USER_NAME" in ids
        assert "USER_MST.CREATED_AT" in ids
        assert "ORDER_TBL.ORDER_ID" in ids
        assert "ORDER_TBL.USER_ID" in ids
        assert "ORDER_TBL.AMOUNT" in ids

    def test_column_physical_names_uppercase(self, result):
        names = {c.physical_name for c in result.columns}
        assert "USER_ID" in names
        assert "USER_NAME" in names

    def test_varchar_data_type(self, result):
        col = next(c for c in result.columns if c.id == "USER_MST.USER_ID")
        assert "VARCHAR" in col.data_type.upper()

    def test_integer_data_type(self, result):
        col = next(c for c in result.columns if c.id == "ORDER_TBL.ORDER_ID")
        assert "INT" in col.data_type.upper()

    def test_decimal_data_type(self, result):
        col = next(c for c in result.columns if c.id == "ORDER_TBL.AMOUNT")
        assert "DECIMAL" in col.data_type.upper() or "NUMERIC" in col.data_type.upper()


# ---------------------------------------------------------------------------
# NOT NULL / nullable
# ---------------------------------------------------------------------------

class TestNullability:
    def test_not_null_columns_are_not_nullable(self, result):
        user_id = next(c for c in result.columns if c.id == "USER_MST.USER_ID")
        assert user_id.nullable is False

    def test_created_at_not_nullable(self, result):
        created_at = next(c for c in result.columns if c.id == "USER_MST.CREATED_AT")
        assert created_at.nullable is False

    def test_order_id_not_nullable(self, result):
        order_id = next(c for c in result.columns if c.id == "ORDER_TBL.ORDER_ID")
        assert order_id.nullable is False

    def test_nullable_columns_have_nullable_true(self, result):
        user_name = next(c for c in result.columns if c.id == "USER_MST.USER_NAME")
        assert user_name.nullable is True

    def test_amount_is_nullable(self, result):
        amount = next(c for c in result.columns if c.id == "ORDER_TBL.AMOUNT")
        assert amount.nullable is True


# ---------------------------------------------------------------------------
# CONTAINS edges
# ---------------------------------------------------------------------------

class TestContainsEdges:
    def test_edge_count_matches_column_count(self, result):
        assert len(result.edges) == len(result.columns)

    def test_edges_are_contains_type(self, result):
        for edge in result.edges:
            assert edge.type == "CONTAINS"

    def test_edges_link_table_to_column(self, result):
        edge_pairs = {(e.source_id, e.target_id) for e in result.edges}
        assert ("USER_MST", "USER_MST.USER_ID") in edge_pairs
        assert ("ORDER_TBL", "ORDER_TBL.AMOUNT") in edge_pairs


# ---------------------------------------------------------------------------
# Schema name prefix
# ---------------------------------------------------------------------------

class TestSchemaName:
    def test_table_id_prefixed_with_schema(self, analyzer):
        result = analyzer.analyze(DDL_TEXT, schema_name="PUBLIC")
        ids = {t.id for t in result.tables}
        assert "PUBLIC.USER_MST" in ids
        assert "PUBLIC.ORDER_TBL" in ids

    def test_column_id_prefixed_with_schema(self, analyzer):
        result = analyzer.analyze(DDL_TEXT, schema_name="PUBLIC")
        ids = {c.id for c in result.columns}
        assert "PUBLIC.USER_MST.USER_ID" in ids

    def test_edge_source_id_prefixed_with_schema(self, analyzer):
        result = analyzer.analyze(DDL_TEXT, schema_name="PUBLIC")
        source_ids = {e.source_id for e in result.edges}
        assert "PUBLIC.USER_MST" in source_ids

    def test_table_schema_name_stored(self, analyzer):
        result = analyzer.analyze(DDL_TEXT, schema_name="PUBLIC")
        for table in result.tables:
            assert table.schema_name == "PUBLIC"


# ---------------------------------------------------------------------------
# Result type
# ---------------------------------------------------------------------------

class TestResultType:
    def test_returns_ddl_analysis_result(self, result):
        assert isinstance(result, DDLAnalysisResult)

    def test_tables_are_table_nodes(self, result):
        for table in result.tables:
            assert isinstance(table, TableNode)

    def test_columns_are_column_nodes(self, result):
        for col in result.columns:
            assert isinstance(col, ColumnNode)

    def test_edges_are_graph_edges(self, result):
        for edge in result.edges:
            assert isinstance(edge, GraphEdge)
