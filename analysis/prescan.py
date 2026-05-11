"""L0 prescan: deterministic Neo4j scan that populates run/domain/feature/entrypoint."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone

from analysis.models import (
    Run, Domain, Feature, Entrypoint, EntrypointKind,
)
from analysis.neo4j_views import Neo4jViews
from analysis.store import AnalysisStore


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def _classify_kind(signature: str, class_name: str | None = None) -> EntrypointKind:
    """Phase 1: heuristic classification based on class name suffix."""
    name = (class_name or signature).lower()
    if "controller" in name or "resource" in name or "endpoint" in name:
        return EntrypointKind.HTTP_API
    if "job" in name or "batch" in name:
        return EntrypointKind.BATCH_JOB
    if "scheduler" in name or "scheduled" in name:
        return EntrypointKind.SCHEDULER
    if "listener" in name or "consumer" in name:
        return EntrypointKind.MESSAGE_CONSUMER
    if signature.endswith(".main(String[])") or signature.endswith(".main()"):
        return EntrypointKind.MAIN
    return EntrypointKind.CLI


def _domain_from_package(package: str, depth: int) -> tuple[str, str]:
    """Take first `depth` segments → use the last segment as domain name."""
    parts = package.split(".")
    prefix = ".".join(parts[:depth])
    name = parts[depth - 1] if len(parts) >= depth else parts[-1]
    return name, prefix


def _class_from_signature(signature: str) -> str | None:
    """Extract the qualified class name from a Soot signature 'com.x.Foo.bar(...)'."""
    paren = signature.find("(")
    head = signature[:paren] if paren > 0 else signature
    if "." not in head:
        return None
    return head.rsplit(".", 1)[0]


class Prescan:
    """Deterministic L0 prescan. No LLM calls."""

    def __init__(self, store: AnalysisStore, views: Neo4jViews, *,
                 project_root: str, domain_split_depth: int = 3) -> None:
        self._store = store
        self._views = views
        self._project_root = project_root
        self._depth = domain_split_depth

    def run(self, scope: dict | None = None) -> str:
        run_id = _new_id("run")
        now = _now()
        self._store.insert_run(Run(
            id=run_id, project_root=self._project_root,
            scope_json=json.dumps(scope or {}),
            status="running", model=None, settings_json=None,
            started_at=now, finished_at=None,
        ))

        # Domains from package prefixes.
        packages = self._views.list_packages()
        domain_by_prefix: dict[str, str] = {}
        for pkg in packages:
            name, prefix = _domain_from_package(pkg["package"], self._depth)
            if prefix in domain_by_prefix:
                continue
            d_id = _new_id("d")
            self._store.insert_domain(Domain(d_id, run_id, name, prefix))
            domain_by_prefix[prefix] = d_id

        # Features: one per class for now (Phase 2 may regroup by suffix patterns).
        feature_by_class: dict[str, str] = {}
        for prefix, d_id in domain_by_prefix.items():
            for cls in self._views.list_classes(package_prefix=prefix):
                f_id = _new_id("f")
                self._store.insert_feature(Feature(
                    id=f_id, run_id=run_id, domain_id=d_id,
                    name=cls["name"], class_signatures=json.dumps([cls["id"]]),
                ))
                feature_by_class[cls["id"]] = (f_id, d_id)

        # Entrypoints.
        for ep in self._views.list_soot_entrypoints():
            signature = ep["signature"]
            class_qn = _class_from_signature(signature)
            class_node_id = f"class::{class_qn}" if class_qn else None
            f_id, d_id = feature_by_class.get(class_node_id, (None, None))
            # Resolve domain from package if feature lookup misses.
            if d_id is None and class_qn:
                pkg = class_qn.rsplit(".", 1)[0]
                _, prefix = _domain_from_package(pkg, self._depth)
                d_id = domain_by_prefix.get(prefix)
            self._store.insert_entrypoint(Entrypoint(
                id=_new_id("ep"), run_id=run_id, domain_id=d_id, feature_id=f_id,
                kind=_classify_kind(signature, class_qn),
                signature=signature, neo4j_node_id=ep["id"],
            ))

        self._store.update_run_status(run_id, status="prescan_done")
        return run_id
