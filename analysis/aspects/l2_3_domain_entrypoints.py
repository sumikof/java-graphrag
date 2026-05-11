"""L2-3-domain-entrypoints: list entrypoints offered by a domain."""

from __future__ import annotations

from collections import Counter

from analysis.aspects.registry import register
from analysis.neo4j_views import Neo4jViews
from analysis.store import AnalysisStore


@register("L2-3-domain-entrypoints")
def build_context(*, store: AnalysisStore, views: Neo4jViews,
                  run_id: str, target_id: str) -> dict:
    domains = {d.id: d for d in store.list_domains(run_id)}
    if target_id not in domains:
        raise ValueError(f"Domain {target_id} not found in run {run_id}")
    domain = domains[target_id]
    eps = [e for e in store.list_entrypoints(run_id) if e.domain_id == target_id]
    by_kind = Counter(e.kind.value for e in eps)
    return {
        "section_code": "L2-3-domain-entrypoints",
        "target": {"id": domain.id, "name": domain.name, "package_prefix": domain.package_prefix},
        "entrypoints": [
            {"id": e.id, "signature": e.signature, "kind": e.kind.value, "feature_id": e.feature_id}
            for e in eps
        ],
        "entrypoint_count_by_kind": dict(by_kind),
        "output_schema_ref": "references/prompt-output-schema.md",
    }
