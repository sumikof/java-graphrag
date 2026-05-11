"""L3-2-feature-classes: constituent classes and roles for a feature."""

from __future__ import annotations

import json

from analysis.aspects.registry import register
from analysis.neo4j_views import Neo4jViews
from analysis.store import AnalysisStore


@register("L3-2-feature-classes")
def build_context(*, store: AnalysisStore, views: Neo4jViews,
                  run_id: str, target_id: str) -> dict:
    features = [f for f in store.list_features(run_id) if f.id == target_id]
    if not features:
        raise ValueError(f"Feature {target_id} not found in run {run_id}")
    feat = features[0]
    class_ids = set(json.loads(feat.class_signatures))
    # Fetch class details from Neo4j (filter on the package prefix that contains them).
    domains = {d.id: d for d in store.list_domains(run_id)}
    domain = domains[feat.domain_id]
    all_classes = views.list_classes(package_prefix=domain.package_prefix)
    classes = [c for c in all_classes if c["id"] in class_ids]
    eps = [e for e in store.list_entrypoints(run_id) if e.feature_id == feat.id]
    return {
        "section_code": "L3-2-feature-classes",
        "target": {"id": feat.id, "name": feat.name, "domain": domain.name},
        "classes": classes,
        "entrypoints_in_feature": [
            {"id": e.id, "signature": e.signature, "kind": e.kind.value}
            for e in eps
        ],
        "output_schema_ref": "references/prompt-output-schema.md",
    }
