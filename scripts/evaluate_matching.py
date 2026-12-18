"""Measured catalogue fixture evaluation; no LLM, network, or agent tasks."""

import json
import time
from pathlib import Path
from statistics import median

from voice_agent.plugins.audio_llm_research_demo import DemoPlugin, KnowledgeRepository


def main():
    repo = KnowledgeRepository(":memory:")
    metadata = repo.import_seed()
    plugin = DemoPlugin(repo)
    records = []
    for key, entry in repo.catalogue().entries.items():
        for method, text in [
            ("canonical", entry.question),
            *[("alias", alias) for alias in entry.aliases],
        ]:
            start = time.perf_counter()
            result = plugin.match(text)
            records.append(
                {
                    "group": method,
                    "query": text,
                    "expected_key": key,
                    "accepted_key": result.accepted_key,
                    "passed": result.accepted_key == key,
                    "outcome": result.outcome,
                    "latency_ms": (time.perf_counter() - start) * 1000,
                }
            )
    for text in [
        "Book me a flight to Delhi.",
        "What is the weather?",
        "Delete my account.",
        "What GPU hardware was used to train SALMONN?",
    ]:
        start = time.perf_counter()
        result = plugin.match(text)
        records.append(
            {
                "group": "negative",
                "query": text,
                "expected_key": None,
                "accepted_key": result.accepted_key,
                "passed": result.accepted_key is None,
                "outcome": result.outcome,
                "latency_ms": (time.perf_counter() - start) * 1000,
            }
        )
    latencies = sorted(record["latency_ms"] for record in records)
    report = {
        "kind": "deterministic catalogue fixtures; not generalized semantic accuracy",
        "catalogue": metadata,
        "sample_count": len(records),
        "passed": sum(record["passed"] for record in records),
        "p50_ms": median(latencies),
        "p95_ms": latencies[min(len(latencies) - 1, int(0.95 * len(latencies)))],
        "cases": records,
    }
    Path("docs/matching-evaluation.json").write_text(
        json.dumps(report, indent=2) + "\n"
    )
    print(
        json.dumps(
            {
                key: value
                for key, value in report.items()
                if key not in ("cases", "catalogue")
            }
        )
    )
    repo.close()


if __name__ == "__main__":
    main()
