"""Controlled real-gateway checks for reply formatting (not audio inference)."""

import argparse
import asyncio
import json
from collections.abc import Callable
from time import perf_counter

import httpx
from dotenv import load_dotenv
from voice_agent.contracts import Settings
from voice_agent.foundation import FoundationGateway, GatewayError
from voice_agent.orchestration.registry import CapabilityRegistry
from voice_agent.plugins.audio_llm_research_demo import DemoPlugin, KnowledgeRepository

CASES: tuple[tuple[str, str, str, str, Callable[[str], bool]], ...] = (
    (
        "moshi_second_number",
        "What latency did the original Moshi paper report?",
        "The paper reported 160 ms theoretical latency and approximately 200 ms measured in practice.",
        "What does the second number mean?",
        lambda reply: (
            "200" in reply
            and any(term in reply for term in ("measured", "practice", "observed"))
        ),
    ),
    (
        "lora_second_benefit",
        "What are two benefits of LoRA?",
        "First, LoRA trains fewer weights. Second, LoRA keeps the original base weights unchanged.",
        "Why is the second benefit useful?",
        lambda reply: (
            any(
                term in reply
                for term in ("base", "original", "pre-trained", "pretrained")
            )
            and any(term in reply for term in ("weights", "parameters", "model"))
        ),
    ),
)


async def probe(deployment_id: str) -> None:
    load_dotenv()
    gateway = FoundationGateway()
    model = await gateway.select(deployment_id, ["text"], "chat")
    async with httpx.AsyncClient(timeout=10, trust_env=False) as client:
        response = await client.get(
            "http://127.0.0.1:8000/api/v1/prompts/general_conversation"
        )
        response.raise_for_status()
        prompt = response.json()
    repo = KnowledgeRepository(":memory:")
    try:
        repo.import_seed()
        catalogue = CapabilityRegistry([DemoPlugin(repo)]).context()
        settings = Settings(temperature=0, max_tokens=1500)
        for label, first, earlier, latest, judge in CASES:
            prior = [
                {"role": "user", "content": first},
                {"role": "assistant", "content": earlier},
            ]
            decision = {"text": latest, "route": "GENERAL_CONVERSATION"}
            old_current = json.dumps(
                {
                    "user_input": "",
                    "understanding": {"intent": latest, "objectives": [latest]},
                    "objectives": [decision],
                    "verified_results": [],
                },
                ensure_ascii=False,
            )
            variants = (
                (
                    "legacy",
                    {
                        "messages": prior,
                        "capability_metadata": catalogue,
                        "route_decisions": [decision],
                    },
                    [],
                    old_current,
                ),
                ("chat_roles", {"messages": []}, prior, latest),
            )
            for variant, context, history, current in variants:
                messages = [
                    {
                        "role": "system",
                        "content": prompt["template"].replace(
                            "{{context}}", json.dumps(context, ensure_ascii=False)
                        ),
                    },
                    *history,
                    {"role": "user", "content": current},
                ]
                start = perf_counter()
                report = {
                    "case": label,
                    "format": variant,
                    "model": model["name"],
                    "runtime": model["runtime"],
                    "prompt_version": prompt["version"],
                    "max_output_tokens": settings.max_tokens,
                }
                try:
                    result = await gateway.text(messages, deployment_id, settings)
                    answer = result["content"]
                    report.update(
                        passed_smoke_check=judge(answer.casefold()), text=answer
                    )
                except GatewayError as error:
                    report.update(passed_smoke_check=False, error=str(error))
                report["wall_ms"] = round((perf_counter() - start) * 1000)
                print(json.dumps(report, ensure_ascii=False), flush=True)
    finally:
        repo.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--deployment-id", required=True, help="Exact Foundation chat deployment ID"
    )
    asyncio.run(probe(parser.parse_args().deployment_id))
