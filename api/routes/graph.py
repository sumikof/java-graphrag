"""Graph route: GET /api/v1/graph/method/{method_id}/impact."""

from fastapi import APIRouter

router = APIRouter()


@router.get("/graph/method/{method_id}/impact")
def get_method_impact(method_id: str, depth: int = 3):
    return {"method_id": method_id, "depth": depth, "impacted": []}
