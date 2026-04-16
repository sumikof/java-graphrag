"""Pydantic v2 data models for graph nodes and edges."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Optional

from pydantic import BaseModel, Field, field_validator


def _now_utc() -> datetime:
    return datetime.now(tz=timezone.utc)


# ---------------------------------------------------------------------------
# Base node
# ---------------------------------------------------------------------------

class GraphNode(BaseModel):
    id: str
    updated_at: datetime = Field(default_factory=_now_utc)
    embedding: Optional[list[float]] = None


# ---------------------------------------------------------------------------
# Concrete node types
# ---------------------------------------------------------------------------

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


class MethodNode(GraphNode):
    name: str
    qualified_name: str
    signature: str
    return_type: str
    parameters: list[str] = []
    annotations: list[str] = []
    javadoc: Optional[str] = None
    line_start: Optional[int] = None
    line_end: Optional[int] = None


class VariableNode(GraphNode):
    name: str
    type: str
    scope: str  # "field" | "local" | "parameter"


class TableNode(GraphNode):
    physical_name: str
    logical_name: Optional[str] = None
    schema_name: Optional[str] = None
    comment: Optional[str] = None


class ColumnNode(GraphNode):
    physical_name: str
    logical_name: Optional[str] = None
    data_type: str
    nullable: bool = True
    comment: Optional[str] = None


class DocumentNode(GraphNode):
    source_id: str
    title: str
    content: str
    doc_type: str  # "jira_ticket" | "design_doc" | "wiki" | "requirements"
    url: Optional[str] = None
    chunk_index: int = 0


class DomainConceptNode(GraphNode):
    name: str
    aliases: list[str] = []
    description: Optional[str] = None


# ---------------------------------------------------------------------------
# Edge model
# ---------------------------------------------------------------------------

class GraphEdge(BaseModel):
    source_id: str
    target_id: str
    type: str  # e.g. "CALLS", "DECLARES", etc.
    properties: dict = Field(default_factory=dict)

    @field_validator("type")
    @classmethod
    def validate_rel_type(cls, v: str) -> str:
        if not re.fullmatch(r"[A-Z][A-Z0-9_]*", v):
            raise ValueError(f"Edge type must be an uppercase Cypher identifier, got: {v!r}")
        return v
