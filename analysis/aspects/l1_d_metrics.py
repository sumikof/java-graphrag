"""L1-D-metrics: system-wide scale metrics."""

from __future__ import annotations

from collections import Counter

from analysis.aspects.registry import register
from analysis.neo4j_views import Neo4jViews
from analysis.store import AnalysisStore


@register("L1-D-metrics")
def build_context(*, store: AnalysisStore, views: Neo4jViews,
                  run_id: str, target_id: str) -> dict:
    eps = store.list_entrypoints(run_id)
    return {
        "section_code": "L1-D-metrics",
        "target": {"id": "SYSTEM", "kind": "system"},
        "neo4j_counts": views.count_node_labels(),
        "run_counts": {
            "domains": len(store.list_domains(run_id)),
            "features": len(store.list_features(run_id)),
            "entrypoints": len(eps),
        },
        "entrypoint_count_by_kind": dict(Counter(e.kind.value for e in eps)),
        "output_schema_ref": "references/prompt-output-schema.md",
    }
