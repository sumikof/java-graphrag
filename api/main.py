"""FastAPI application entry point."""

from fastapi import FastAPI
from api.routes import query, graph, pipeline

app = FastAPI(title="Java GraphRAG API", version="1.0.0")
app.include_router(query.router, prefix="/api/v1")
app.include_router(graph.router, prefix="/api/v1")
app.include_router(pipeline.router, prefix="/api/v1")


@app.get("/api/v1/health")
def health():
    return {"status": "ok"}
