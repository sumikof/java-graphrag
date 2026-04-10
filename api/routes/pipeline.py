"""Pipeline routes: POST /api/v1/pipeline/run, GET /api/v1/pipeline/status."""

from fastapi import APIRouter

router = APIRouter()


@router.post("/pipeline/run")
def run_pipeline():
    return {"status": "triggered"}


@router.get("/pipeline/status")
def pipeline_status():
    return {"status": "idle"}
