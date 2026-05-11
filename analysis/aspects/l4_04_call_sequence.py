"""L4-04-call-sequence: outgoing call chain context for an entrypoint."""

from __future__ import annotations

from analysis.aspects.registry import register
from analysis.neo4j_views import Neo4jViews
from analysis.store import AnalysisStore


@register("L4-04-call-sequence")
def build_context(*, store: AnalysisStore, views: Neo4jViews,
                  run_id: str, target_id: str) -> dict:
    """Return the prompt context for the call-sequence section of an entrypoint."""
    eps = [e for e in store.list_entrypoints(run_id) if e.id == target_id]
    if not eps:
        raise ValueError(f"Entrypoint {target_id} not found in run {run_id}")
    ep = eps[0]
    chains = views.get_call_chain(
        seed_id=ep.neo4j_node_id, direction="OUTGOING", depth=4
    )
    return {
        "section_code": "L4-04-call-sequence",
        "target": {
            "id": ep.id,
            "signature": ep.signature,
            "kind": ep.kind.value,
            "neo4j_node_id": ep.neo4j_node_id,
        },
        "call_chains": chains,
        "output_schema_ref": "references/prompt-output-schema.md",
    }
