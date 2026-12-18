"""Native ATF-style fixture evaluation through the shared agent Engine.

This is an explicit, small synthetic text suite, not a benchmark dataset. Results
are measured from actual invocations; deterministic tests replace the gateway only
inside temporary test applications.
"""

import asyncio
import csv
import io
import json
import re
import time
from collections.abc import Callable
from typing import Literal

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from pydantic import Field
from voice_agent.contracts import Contract, Input
from voice_agent.storage import now, redact, uid


class Expectations(Contract):
    entity_values: list[str] = Field(default_factory=list)
    constraint_contains: list[str] = Field(default_factory=list)
    correction_contains: list[str] = Field(default_factory=list)
    intent_contains: list[str] = Field(default_factory=list)
    ambiguities_nonempty: bool = False


class EvaluationCase(Contract):
    id: str
    text: str
    expected: Expectations


class EvaluationDataset(Contract):
    id: str
    version: int
    name: str
    description: str
    kind: Literal["synthetic_text_fixtures"] = "synthetic_text_fixtures"
    cases: list[EvaluationCase]


class EvaluationRequest(Contract):
    dataset_id: Literal["understanding-smoke-v1"] = "understanding-smoke-v1"
    deployment_id: str = Field(min_length=1, max_length=200)
    context_provider: Literal["empty", "fixture"] | None = None


class EvaluationCheck(Contract):
    dimension: Literal["understanding", "trajectory", "reliability"] = "understanding"
    name: str
    passed: bool
    expected: object = None
    observed: object = None


DATASETS = {
    "understanding-smoke-v1": EvaluationDataset(
        id="understanding-smoke-v1",
        version=1,
        name="Understanding smoke fixtures v1",
        description=(
            "Three handwritten synthetic text fixtures. Checks match explicit values "
            "and lexical fragments; they are sanity checks, not semantic benchmark accuracy."
        ),
        cases=[
            EvaluationCase(
                id="train-budget",
                text="Find a train from Mumbai to Delhi tomorrow, under 2000 INR.",
                expected=Expectations(
                    entity_values=["Mumbai", "Delhi"],
                    constraint_contains=["2000"],
                    intent_contains=["train"],
                ),
            ),
            EvaluationCase(
                id="destination-correction",
                text=(
                    "I said Delhi, but change my destination to Pune. "
                    "Keep my budget below 2000 INR."
                ),
                expected=Expectations(
                    entity_values=["Pune"],
                    constraint_contains=["2000"],
                    correction_contains=["Delhi"],
                ),
            ),
            EvaluationCase(
                id="ambiguous-reference",
                text="Book it for tomorrow.",
                expected=Expectations(ambiguities_nonempty=True),
            ),
        ],
    )
}


def _normalise(value: object) -> str:
    return " ".join(str(value).casefold().split())


def _leaves(value: object) -> list[str]:
    if isinstance(value, dict):
        return [leaf for item in value.values() for leaf in _leaves(item)]
    if isinstance(value, list):
        return [leaf for item in value for leaf in _leaves(item)]
    return [_normalise(value)]


def _contains(observed: object, expected: str) -> bool:
    needle = _normalise(expected)
    return any(
        re.search(r"(?<!\w)" + re.escape(needle) + r"(?!\w)", value) is not None
        for value in _leaves(observed)
    )


def check_semantic(semantic: dict, expected: Expectations) -> list[dict]:
    checks = []
    for name, values, observed in (
        (
            "entity_value",
            expected.entity_values,
            [semantic.get("entities", {}), semantic.get("parameters", {})],
        ),
        (
            "constraint_fragment",
            expected.constraint_contains,
            semantic.get("constraints", []),
        ),
        (
            "correction_fragment",
            expected.correction_contains,
            semantic.get("corrections", []),
        ),
        ("intent_fragment", expected.intent_contains, semantic.get("intent", "")),
    ):
        for value in values:
            checks.append(
                EvaluationCheck(
                    name=f"{name}:{value}",
                    passed=_contains(observed, value),
                    expected=value,
                    observed=observed,
                ).model_dump()
            )
    if expected.ambiguities_nonempty:
        ambiguities = semantic.get("ambiguities", [])
        checks.append(
            EvaluationCheck(
                name="ambiguity_present",
                passed=bool(ambiguities),
                expected="one or more explicit ambiguities",
                observed=ambiguities,
            ).model_dump()
        )
    return checks


def percentile(values: list[float], quantile: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    position = (len(ordered) - 1) * quantile
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    return round(
        ordered[lower] + (ordered[upper] - ordered[lower]) * (position - lower), 2
    )


def _csv_value(value: object) -> str:
    value = str(value if value is not None else "")
    return "'" + value if value.startswith(("=", "+", "-", "@")) else value


def initialize_evaluations(store) -> None:
    """Mark interrupted evaluator requests aborted; never rerun model calls."""
    for row in store.rows("SELECT id,payload FROM evaluations"):
        run = json.loads(row["payload"])
        if run.get("status") == "running":
            run["status"] = "aborted"
            run["completed_at"] = now()
            run["error"] = (
                "Server restarted before this evaluation completed. No model request was replayed."
            )
            store.write(
                "UPDATE evaluations SET payload=? WHERE id=?",
                (json.dumps(redact(run)), row["id"]),
            )


def evaluation_router(
    get_store: Callable, get_engine: Callable, get_settings: Callable
) -> APIRouter:
    """Create routes without owning another Engine or storage connection."""
    router = APIRouter(prefix="/api/v1", tags=["evaluation"])
    lock = asyncio.Lock()

    def load_run(run_id: str) -> dict:
        rows = get_store().rows("SELECT payload FROM evaluations WHERE id=?", (run_id,))
        if not rows:
            raise HTTPException(404, "Evaluation not found")
        return json.loads(rows[0]["payload"])

    @router.get("/evaluation-datasets")
    async def datasets():
        return [
            {**dataset.model_dump(), "case_count": len(dataset.cases)}
            for dataset in DATASETS.values()
        ]

    @router.post("/evaluations")
    async def run_evaluation(request: EvaluationRequest):
        if lock.locked():
            raise HTTPException(409, "An evaluation run is already active.")
        async with lock:
            dataset = DATASETS[request.dataset_id].model_copy(deep=True)
            configuration = get_settings().model_copy(deep=True)
            configuration.deployment_id = request.deployment_id
            if request.context_provider is not None:
                configuration.context_provider = request.context_provider
            run = {
                "id": uid(),
                "kind": "native_fixture_evaluation",
                "status": "running",
                "dataset": dataset.model_dump(exclude={"cases"}),
                "configuration": configuration.model_dump(),
                "selected_deployment_id": request.deployment_id,
                "started_at": now(),
                "completed_at": None,
                "cases": [],
                "limitations": [
                    "Handwritten synthetic text fixtures, not a benchmark dataset.",
                    "Lexical fragments and entity values are sanity checks, not semantic accuracy.",
                    "Three samples do not establish stable p50/p95 latency estimates.",
                    "No audio endpoint, VAD, restart or instrumentation-overhead metric is measured by this suite.",
                ],
            }
            store = get_store()
            store.write(
                "INSERT INTO evaluations VALUES(?,?)", (run["id"], json.dumps(run))
            )
            start = time.monotonic()
            try:
                for case in dataset.cases:
                    session_id = store.session()["id"]
                    case_start = time.monotonic()
                    result = await get_engine().execute(
                        session_id,
                        Input(text=case.text, deployment_id=request.deployment_id),
                        configuration.model_copy(deep=True),
                    )
                    turn = result.get("turn")
                    checks = check_semantic(
                        turn["semantic"] if turn else {}, case.expected
                    )
                    records = store.turns(session_id)
                    checks.append(
                        EvaluationCheck(
                            name="single_valid_commit",
                            dimension="trajectory",
                            passed=bool(turn) and len(records) == 1,
                            expected="exactly one validated commitment",
                            observed=len(records),
                        ).model_dump()
                    )
                    checks.append(
                        EvaluationCheck(
                            name="raw_audio_not_retained",
                            dimension="reliability",
                            passed=all(
                                not record.get("audio_retained", False)
                                for record in records
                            ),
                            expected=False,
                            observed=[
                                record.get("audio_retained") for record in records
                            ],
                        ).model_dump()
                    )
                    run["cases"].append(
                        redact(
                            {
                                "case_id": case.id,
                                "status": "passed"
                                if not result.get("error")
                                and all(check["passed"] for check in checks)
                                else "failed",
                                "session_id": session_id,
                                "request_id": result.get("request_id"),
                                "trace_id": result.get("trace_id"),
                                "latency_ms": round(
                                    (time.monotonic() - case_start) * 1000, 2
                                ),
                                "input": case.text,
                                "expected": case.expected.model_dump(),
                                "actual": turn["semantic"] if turn else None,
                                "model": turn.get("model") if turn else None,
                                "checks": checks,
                                "error": result.get("error"),
                            }
                        )
                    )
                    store.write(
                        "UPDATE evaluations SET payload=? WHERE id=?",
                        (json.dumps(run), run["id"]),
                    )
                run["status"] = "completed"
            except asyncio.CancelledError:
                run["status"] = "aborted"
                raise
            except Exception as error:  # noqa: BLE001 — evaluation boundary preserves measured partial results
                run["status"] = "failed"
                run["error"] = redact(str(error))
            finally:
                run["completed_at"] = now()
                all_checks = [
                    check for case in run["cases"] for check in case["checks"]
                ]
                passed = sum(check["passed"] for check in all_checks)
                passed_cases = sum(case["status"] == "passed" for case in run["cases"])
                run["summary"] = {
                    "case_count": len(run["cases"]),
                    "planned_case_count": len(dataset.cases),
                    "passed_cases": passed_cases,
                    "failed_cases": len(run["cases"]) - passed_cases,
                    "checks_passed": passed,
                    "checks_total": len(all_checks),
                    "fixture_check_pass_rate": round(passed / len(all_checks), 4)
                    if all_checks
                    else None,
                }
                latencies = [case["latency_ms"] for case in run["cases"]]
                run["dimensions"] = {}
                for dimension in ("understanding", "trajectory", "reliability"):
                    dimension_checks = [
                        check for check in all_checks if check["dimension"] == dimension
                    ]
                    dimension_passed = sum(
                        check["passed"] for check in dimension_checks
                    )
                    run["dimensions"][dimension] = {
                        "checks_passed": dimension_passed,
                        "checks_total": len(dimension_checks),
                        "fixture_check_pass_rate": round(
                            dimension_passed / len(dimension_checks), 4
                        )
                        if dimension_checks
                        else None,
                    }
                run["performance"] = {
                    "sample_count": len(latencies),
                    "p50_ms": percentile(latencies, 0.5),
                    "p95_ms": percentile(latencies, 0.95),
                    "total_ms": round((time.monotonic() - start) * 1000, 2),
                }
                store.write(
                    "UPDATE evaluations SET payload=? WHERE id=?",
                    (json.dumps(redact(run)), run["id"]),
                )
            return run

    @router.get("/evaluations/{run_id}")
    async def get_evaluation(run_id: str):
        return load_run(run_id)

    @router.get("/evaluations/{run_id}/export")
    async def export_evaluation(run_id: str, format: Literal["json", "csv"] = "json"):
        run = redact(load_run(run_id))
        if format == "json":
            return Response(
                json.dumps(run, indent=2),
                media_type="application/json",
                headers={
                    "Content-Disposition": f'attachment; filename="evaluation-{run["id"]}.json"'
                },
            )
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(
            [
                "case_id",
                "status",
                "session_id",
                "request_id",
                "trace_id",
                "latency_ms",
                "checks_passed",
                "checks_total",
                "error",
            ]
        )
        for case in run["cases"]:
            writer.writerow(
                [
                    _csv_value(value)
                    for value in [
                        case["case_id"],
                        case["status"],
                        case["session_id"],
                        case["request_id"],
                        case["trace_id"],
                        case["latency_ms"],
                        sum(check["passed"] for check in case["checks"]),
                        len(case["checks"]),
                        case.get("error"),
                    ]
                ]
            )
        return Response(
            output.getvalue(),
            media_type="text/csv",
            headers={
                "Content-Disposition": f'attachment; filename="evaluation-{run["id"]}.csv"'
            },
        )

    return router
