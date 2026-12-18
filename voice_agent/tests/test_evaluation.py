"""Deterministic evaluator software checks, separate from real-model evidence."""

import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from voice_agent.backend.evaluation import (
    evaluation_router,
    initialize_evaluations,
    percentile,
)
from voice_agent.contracts import Settings
from voice_agent.core import Engine
from voice_agent.storage import Store


class EvaluationFixtureGateway:
    def __init__(self):
        self.calls = []

    async def understand(self, item, configuration, context):
        self.calls.append((item.deployment_id, configuration.model_dump(), context))
        correction = "Pune" in item.text
        ambiguous = "Book it" in item.text
        return {
            "semantic": {
                "speech_act": "request",
                "intent": "find train",
                "objectives": [],
                "entities": {
                    "destination": "Pune" if correction else "Delhi",
                    "origin": "Mumbai",
                },
                "parameters": {},
                "constraints": ["budget under 2000 INR"],
                "dependencies": [],
                "corrections": ["Changed Delhi to Pune"] if correction else [],
                "ambiguities": ["Reference it is unspecified"] if ambiguous else [],
            },
            "model": {"name": "deterministic evaluation fixture; not a real model"},
            "latency_ms": 0,
        }


@pytest.fixture
def evaluator(tmp_path):
    store = Store(str(tmp_path / "evaluation.sqlite"))
    gateway = EvaluationFixtureGateway()
    engine = Engine(store, gateway)
    current = Settings()
    app = FastAPI()
    app.include_router(
        evaluation_router(lambda: store, lambda: engine, lambda: current)
    )
    with TestClient(app) as client:
        yield client, store, gateway, current
    store.db.close()


def test_native_evaluation_records_actual_checks_and_exports(evaluator):
    client, store, gateway, configuration = evaluator
    dataset = client.get("/api/v1/evaluation-datasets").json()[0]
    assert dataset["version"] == 1 and dataset["case_count"] == 3
    run = client.post(
        "/api/v1/evaluations",
        json={"deployment_id": "fixture-deployment", "context_provider": "fixture"},
    ).json()
    assert run["status"] == "completed"
    assert run["summary"]["case_count"] == run["summary"]["passed_cases"] == 3
    assert run["summary"]["checks_total"] == run["summary"]["checks_passed"] == 14
    assert all(case["trace_id"] for case in run["cases"])
    assert len({case["session_id"] for case in run["cases"]}) == 3
    assert all(call[0] == "fixture-deployment" for call in gateway.calls)
    assert (
        configuration.context_provider == "empty"
        and configuration.deployment_id is None
    )
    assert run["performance"]["sample_count"] == 3
    assert run["performance"]["p95_ms"] >= run["performance"]["p50_ms"] >= 0
    persisted = json.loads(store.rows("SELECT payload FROM evaluations")[0]["payload"])
    assert persisted["id"] == run["id"]
    assert (
        client.get("/api/v1/evaluations/" + run["id"]).json()["summary"]
        == run["summary"]
    )
    csv = client.get(f"/api/v1/evaluations/{run['id']}/export?format=csv")
    assert csv.status_code == 200 and "text/csv" in csv.headers["content-type"]
    assert len(csv.text.splitlines()) == 4 and "trace_id" in csv.text.splitlines()[0]
    assert (
        client.get(f"/api/v1/evaluations/{run['id']}/export?format=json").json()["id"]
        == run["id"]
    )


def test_missing_and_unapproved_dataset_rejected(evaluator):
    client, *_ = evaluator
    assert client.post("/api/v1/evaluations", json={}).status_code == 422
    assert (
        client.post(
            "/api/v1/evaluations",
            json={"deployment_id": "fixture", "dataset_id": "arbitrary-path"},
        ).status_code
        == 422
    )
    assert client.get("/api/v1/evaluations/missing").status_code == 404


def test_failed_execution_is_not_successful_fixture_metric(evaluator):
    client, _, gateway, _ = evaluator

    async def broken(*args):
        raise ValueError("selected gateway failed")

    gateway.understand = broken
    run = client.post("/api/v1/evaluations", json={"deployment_id": "fixture"}).json()
    assert run["summary"]["passed_cases"] == 0
    assert run["summary"]["failed_cases"] == 3
    assert all(case["error"] and case["actual"] is None for case in run["cases"])
    assert all(
        not next(c for c in case["checks"] if c["name"] == "single_valid_commit")[
            "passed"
        ]
        for case in run["cases"]
    )


def test_percentile_is_measured_interpolation():
    assert percentile([], 0.95) is None
    assert percentile([1, 3, 2], 0.5) == 2
    assert percentile([1, 3, 2], 0.95) == 2.9


def test_restart_marks_incomplete_run_aborted_without_rerun(evaluator):
    _, store, gateway, _ = evaluator
    store.write(
        "INSERT INTO evaluations VALUES(?,?)",
        (
            "interrupted",
            json.dumps({"id": "interrupted", "status": "running", "cases": []}),
        ),
    )
    initialize_evaluations(store)
    run = json.loads(
        store.rows("SELECT payload FROM evaluations WHERE id='interrupted'")[0][
            "payload"
        ]
    )
    assert run["status"] == "aborted" and run["completed_at"]
    assert not gateway.calls
