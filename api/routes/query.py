"""Query route: POST /api/v1/query."""

from fastapi import APIRouter
from pydantic import BaseModel

router = APIRouter()


class QueryRequest(BaseModel):
    question: str
    options: dict = {}


class QueryResponse(BaseModel):
    report: str
    seed_nodes: list[dict] = []
    impacted_nodes: list[dict] = []
    related_documents: list[dict] = []


@router.post("/query", response_model=QueryResponse)
def run_query(request: QueryRequest):
    # Stub implementation — full wiring requires a running Neo4j instance
    return QueryResponse(report="Query received: " + request.question)
