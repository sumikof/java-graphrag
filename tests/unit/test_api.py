"""Tests for FastAPI endpoints."""

import pytest
from fastapi.testclient import TestClient

from api.main import app

client = TestClient(app)


def test_health_returns_ok():
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_query_endpoint_returns_200():
    response = client.post(
        "/api/v1/query",
        json={"question": "Which methods handle payment?"},
    )
    assert response.status_code == 200


def test_query_endpoint_returns_report():
    response = client.post(
        "/api/v1/query",
        json={"question": "test question"},
    )
    data = response.json()
    assert "report" in data
    assert isinstance(data["report"], str)


def test_query_endpoint_report_contains_question():
    response = client.post(
        "/api/v1/query",
        json={"question": "How does inventory work?"},
    )
    data = response.json()
    assert "How does inventory work?" in data["report"]


def test_query_endpoint_with_options():
    response = client.post(
        "/api/v1/query",
        json={"question": "test", "options": {"depth": 5}},
    )
    assert response.status_code == 200


def test_query_response_has_seed_nodes():
    response = client.post("/api/v1/query", json={"question": "test"})
    data = response.json()
    assert "seed_nodes" in data
    assert isinstance(data["seed_nodes"], list)


def test_query_response_has_impacted_nodes():
    response = client.post("/api/v1/query", json={"question": "test"})
    data = response.json()
    assert "impacted_nodes" in data
    assert isinstance(data["impacted_nodes"], list)


def test_query_response_has_related_documents():
    response = client.post("/api/v1/query", json={"question": "test"})
    data = response.json()
    assert "related_documents" in data
    assert isinstance(data["related_documents"], list)


def test_get_method_impact_returns_200():
    response = client.get("/api/v1/graph/method/com.example.PayService.pay/impact")
    assert response.status_code == 200


def test_get_method_impact_response_contains_method_id():
    response = client.get("/api/v1/graph/method/myMethod/impact")
    data = response.json()
    assert data["method_id"] == "myMethod"


def test_get_method_impact_default_depth():
    response = client.get("/api/v1/graph/method/m1/impact")
    data = response.json()
    assert data["depth"] == 3


def test_get_method_impact_custom_depth():
    response = client.get("/api/v1/graph/method/m1/impact?depth=5")
    data = response.json()
    assert data["depth"] == 5


def test_pipeline_run_returns_triggered():
    response = client.post("/api/v1/pipeline/run")
    assert response.status_code == 200
    assert response.json() == {"status": "triggered"}


def test_pipeline_status_returns_idle():
    response = client.get("/api/v1/pipeline/status")
    assert response.status_code == 200
    assert response.json() == {"status": "idle"}
