"""DDL analyzer: parse CREATE TABLE statements using sqlglot."""

import logging
from dataclasses import dataclass, field

import sqlglot
import sqlglot.expressions as exp

from graph.models import TableNode, ColumnNode, GraphEdge

logger = logging.getLogger(__name__)


@dataclass
class DDLAnalysisResult:
    tables: list[TableNode] = field(default_factory=list)
    columns: list[ColumnNode] = field(default_factory=list)
    edges: list[GraphEdge] = field(default_factory=list)  # CONTAINS edges


class DDLAnalyzer:
    """Parse DDL text and extract TableNode, ColumnNode and CONTAINS edges."""

    def analyze(self, ddl_text: str, schema_name: str | None = None) -> DDLAnalysisResult:
        """Parse DDL text containing one or more CREATE TABLE statements."""
        result = DDLAnalysisResult()

        try:
            statements = sqlglot.parse(ddl_text, error_level=sqlglot.ErrorLevel.WARN)
        except Exception as exc:
            logger.warning("Failed to parse DDL: %s", exc)
            return result

        for stmt in statements:
            if stmt is None:
                continue
            if not isinstance(stmt, exp.Create):
                continue
            if stmt.kind != "TABLE":
                continue

            self._process_create_table(stmt, schema_name, result)

        return result

    def analyze_file(self, file_path: str, schema_name: str | None = None) -> DDLAnalysisResult:
        """Read a DDL file and analyze it."""
        with open(file_path, "r", encoding="utf-8") as fh:
            ddl_text = fh.read()
        return self.analyze(ddl_text, schema_name=schema_name)

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _process_create_table(
        self,
        stmt: exp.Create,
        schema_name: str | None,
        result: DDLAnalysisResult,
    ) -> None:
        # --- Table name ---
        schema_node = stmt.this  # exp.Schema or exp.Table
        table_node = schema_node.this if isinstance(schema_node, exp.Schema) else schema_node
        table_name = table_node.name.upper() if table_node else None
        if not table_name:
            return

        physical_name = table_name
        table_id = f"{schema_name}.{physical_name}" if schema_name else physical_name

        # --- Table comment (SchemaCommentProperty) ---
        comment: str | None = None
        for prop in stmt.find_all(exp.SchemaCommentProperty):
            comment = prop.text("this")
            break

        table_node = TableNode(
            id=table_id,
            physical_name=physical_name,
            logical_name=None,
            schema_name=schema_name,
            comment=comment,
        )
        result.tables.append(table_node)

        # --- Columns ---
        schema_expr = stmt.find(exp.Schema)
        if schema_expr is None:
            return

        for col_def in schema_expr.find_all(exp.ColumnDef):
            self._process_column(col_def, table_id, result)

    def _process_column(
        self,
        col_def: exp.ColumnDef,
        table_id: str,
        result: DDLAnalysisResult,
    ) -> None:
        col_name = (col_def.name or "").upper()
        if not col_name:
            return

        column_id = f"{table_id}.{col_name}"

        # Data type
        dtype_expr = col_def.find(exp.DataType)
        data_type = dtype_expr.sql() if dtype_expr else "UNKNOWN"

        # Nullability: nullable unless NOT NULL constraint present
        nullable = True
        for constraint in col_def.find_all(exp.ColumnConstraint):
            if isinstance(constraint.find(exp.NotNullColumnConstraint), exp.NotNullColumnConstraint):
                nullable = False
                break

        # Column comment
        col_comment: str | None = None
        for prop in col_def.find_all(exp.SchemaCommentProperty):
            col_comment = prop.text("this")
            break

        column_node = ColumnNode(
            id=column_id,
            physical_name=col_name,
            data_type=data_type,
            nullable=nullable,
            comment=col_comment,
        )
        result.columns.append(column_node)

        edge = GraphEdge(source_id=table_id, target_id=column_id, type="CONTAINS")
        result.edges.append(edge)
