"""Tests for graph/models.py"""
from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from graph.models import (
    ClassNode,
    ColumnNode,
    DocumentNode,
    DomainConceptNode,
    GraphEdge,
    GraphNode,
    MethodNode,
    TableNode,
    VariableNode,
)


# ---------------------------------------------------------------------------
# GraphNode (base)
# ---------------------------------------------------------------------------

def test_graph_node_requires_id():
    """GraphNode requires an id field."""
    node = GraphNode(id="abc")
    assert node.id == "abc"


def test_graph_node_updated_at_default():
    """updated_at is auto-populated and is a datetime."""
    node = GraphNode(id="x")
    assert isinstance(node.updated_at, datetime)


def test_graph_node_embedding_optional():
    """embedding defaults to None."""
    node = GraphNode(id="x")
    assert node.embedding is None


def test_graph_node_embedding_set():
    """embedding can be set to a list of floats."""
    node = GraphNode(id="x", embedding=[0.1, 0.2, 0.3])
    assert node.embedding == [0.1, 0.2, 0.3]


# ---------------------------------------------------------------------------
# ClassNode
# ---------------------------------------------------------------------------

def test_class_node_required_fields():
    """ClassNode validates required fields."""
    node = ClassNode(
        id="com.example.Foo",
        name="Foo",
        qualified_name="com.example.Foo",
        type="class",
        file_path="src/main/java/com/example/Foo.java",
        package="com.example",
    )
    assert node.name == "Foo"
    assert node.type == "class"


def test_class_node_defaults():
    """ClassNode list fields default to empty lists, optional fields to None."""
    node = ClassNode(
        id="x",
        name="Bar",
        qualified_name="pkg.Bar",
        type="interface",
        file_path="Bar.java",
        package="pkg",
    )
    assert node.annotations == []
    assert node.implements == []
    assert node.extends is None
    assert node.source_hash is None


def test_class_node_optional_fields():
    """ClassNode accepts optional fields."""
    node = ClassNode(
        id="x",
        name="Baz",
        qualified_name="pkg.Baz",
        type="abstract_class",
        file_path="Baz.java",
        package="pkg",
        annotations=["@Entity"],
        implements=["Serializable"],
        extends="BaseBaz",
        source_hash="deadbeef",
    )
    assert node.extends == "BaseBaz"
    assert node.source_hash == "deadbeef"


# ---------------------------------------------------------------------------
# MethodNode
# ---------------------------------------------------------------------------

def test_method_node_required_fields():
    """MethodNode validates required fields."""
    node = MethodNode(
        id="m1",
        name="doSomething",
        qualified_name="com.example.Foo#doSomething",
        signature="void doSomething(String s)",
        return_type="void",
    )
    assert node.return_type == "void"


def test_method_node_defaults():
    """MethodNode list/optional fields have correct defaults."""
    node = MethodNode(
        id="m1",
        name="run",
        qualified_name="pkg.Runner#run",
        signature="void run()",
        return_type="void",
    )
    assert node.parameters == []
    assert node.annotations == []
    assert node.javadoc is None
    assert node.line_start is None
    assert node.line_end is None


def test_method_node_with_optional_fields():
    """MethodNode accepts line numbers and javadoc."""
    node = MethodNode(
        id="m2",
        name="compute",
        qualified_name="pkg.Calc#compute",
        signature="int compute(int a, int b)",
        return_type="int",
        parameters=["int a", "int b"],
        javadoc="/** Computes sum */",
        line_start=10,
        line_end=20,
    )
    assert node.line_start == 10
    assert node.line_end == 20


# ---------------------------------------------------------------------------
# VariableNode
# ---------------------------------------------------------------------------

def test_variable_node_required_fields():
    """VariableNode validates required fields."""
    node = VariableNode(id="v1", name="count", type="int", scope="field")
    assert node.scope == "field"


def test_variable_node_scopes():
    """VariableNode accepts valid scope values."""
    for scope in ("field", "local", "parameter"):
        node = VariableNode(id="v", name="x", type="String", scope=scope)
        assert node.scope == scope


# ---------------------------------------------------------------------------
# TableNode
# ---------------------------------------------------------------------------

def test_table_node_required_fields():
    """TableNode validates required fields."""
    node = TableNode(id="t1", physical_name="users")
    assert node.physical_name == "users"


def test_table_node_defaults():
    """TableNode optional fields default to None."""
    node = TableNode(id="t1", physical_name="orders")
    assert node.logical_name is None
    assert node.schema_name is None
    assert node.comment is None


# ---------------------------------------------------------------------------
# ColumnNode
# ---------------------------------------------------------------------------

def test_column_node_required_fields():
    """ColumnNode validates required fields."""
    node = ColumnNode(id="c1", physical_name="user_id", data_type="BIGINT")
    assert node.data_type == "BIGINT"


def test_column_node_nullable_default():
    """ColumnNode nullable defaults to True."""
    node = ColumnNode(id="c1", physical_name="col", data_type="VARCHAR")
    assert node.nullable is True


def test_column_node_not_nullable():
    """ColumnNode nullable can be set to False."""
    node = ColumnNode(id="c1", physical_name="pk", data_type="INT", nullable=False)
    assert node.nullable is False


# ---------------------------------------------------------------------------
# DocumentNode
# ---------------------------------------------------------------------------

def test_document_node_required_fields():
    """DocumentNode validates required fields."""
    node = DocumentNode(
        id="doc1",
        source_id="JIRA-123",
        title="Fix the bug",
        content="Description of the bug",
        doc_type="jira_ticket",
    )
    assert node.doc_type == "jira_ticket"


def test_document_node_defaults():
    """DocumentNode has correct defaults."""
    node = DocumentNode(
        id="doc1",
        source_id="DOC-1",
        title="Design Doc",
        content="...",
        doc_type="design_doc",
    )
    assert node.url is None
    assert node.chunk_index == 0


# ---------------------------------------------------------------------------
# DomainConceptNode
# ---------------------------------------------------------------------------

def test_domain_concept_node_required_fields():
    """DomainConceptNode validates required fields."""
    node = DomainConceptNode(id="dc1", name="Payment")
    assert node.name == "Payment"


def test_domain_concept_node_defaults():
    """DomainConceptNode has correct defaults."""
    node = DomainConceptNode(id="dc1", name="Order")
    assert node.aliases == []
    assert node.description is None


# ---------------------------------------------------------------------------
# GraphEdge
# ---------------------------------------------------------------------------

def test_graph_edge_required_fields():
    """GraphEdge validates required fields."""
    edge = GraphEdge(source_id="a", target_id="b", type="CALLS")
    assert edge.type == "CALLS"


def test_graph_edge_properties_default():
    """GraphEdge properties defaults to empty dict."""
    edge = GraphEdge(source_id="a", target_id="b", type="DECLARES")
    assert edge.properties == {}


def test_graph_edge_with_properties():
    """GraphEdge accepts extra properties."""
    edge = GraphEdge(
        source_id="a",
        target_id="b",
        type="USES",
        properties={"weight": 1.0, "since": "2024"},
    )
    assert edge.properties["weight"] == 1.0


def test_graph_edge_invalid_type_lowercase():
    """GraphEdge raises ValidationError for lowercase edge types."""
    with pytest.raises(ValidationError):
        GraphEdge(source_id="a", target_id="b", type="calls")


def test_graph_edge_invalid_type_special_chars():
    """GraphEdge raises ValidationError for edge types with special characters."""
    with pytest.raises(ValidationError):
        GraphEdge(source_id="a", target_id="b", type="CALLS-INVALID")


def test_graph_edge_invalid_type_starts_with_digit():
    """GraphEdge raises ValidationError for edge types starting with a digit."""
    with pytest.raises(ValidationError):
        GraphEdge(source_id="a", target_id="b", type="1CALLS")


def test_graph_edge_valid_type_with_underscore():
    """GraphEdge accepts uppercase edge types with underscores."""
    edge = GraphEdge(source_id="a", target_id="b", type="HAS_FIELD")
    assert edge.type == "HAS_FIELD"
