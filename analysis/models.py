"""Dataclasses and enums for the analysis run model."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Optional


class Level(str, Enum):
    L1 = "L1"
    L2 = "L2"
    L3 = "L3"
    L4 = "L4"


class TargetKind(str, Enum):
    SYSTEM = "system"
    DOMAIN = "domain"
    FEATURE = "feature"
    ENTRYPOINT = "entrypoint"


class SectionStatus(str, Enum):
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    DONE = "done"
    FAILED = "failed"
    SKIPPED = "skipped"
    INVALIDATED = "invalidated"


class EntrypointKind(str, Enum):
    HTTP_API = "http_api"
    BATCH_JOB = "batch_job"
    SCHEDULER = "scheduler"
    MESSAGE_CONSUMER = "message_consumer"
    CLI = "cli"
    MAIN = "main"


@dataclass
class Run:
    id: str
    project_root: str
    scope_json: str
    status: str
    model: Optional[str]
    settings_json: Optional[str]
    started_at: str
    finished_at: Optional[str]


@dataclass
class Domain:
    id: str
    run_id: str
    name: str
    package_prefix: str


@dataclass
class Feature:
    id: str
    run_id: str
    domain_id: str
    name: str
    class_signatures: str  # JSON array string


@dataclass
class Entrypoint:
    id: str
    run_id: str
    domain_id: Optional[str]
    feature_id: Optional[str]
    kind: EntrypointKind
    signature: str
    neo4j_node_id: str


@dataclass
class Section:
    id: str
    run_id: str
    level: Level
    target_kind: TargetKind
    target_id: str
    section_code: str
    status: SectionStatus
    content_md: Optional[str]
    summary_md: Optional[str]
    model: Optional[str]
    tokens_in: Optional[int]
    tokens_out: Optional[int]
    error: Optional[str]
    created_at: str
    updated_at: str


@dataclass
class Evidence:
    id: str
    section_id: str
    source_type: str  # "neo4j" | "file" | "doc_chunk"
    ref: str
    line_range: Optional[str]
    excerpt: Optional[str]
