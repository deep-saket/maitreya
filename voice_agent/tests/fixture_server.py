"""Deterministic browser-test server. Never imported by normal application startup."""

import json
import os
from contextlib import asynccontextmanager
from tempfile import TemporaryDirectory

from test_core import FixtureGateway
from voice_agent.backend.app import ORIGINS, app, lifespan

ORIGINS.add("http://127.0.0.1:8011")


class BrowserFixture(FixtureGateway):
    voice_index = 0

    async def understand(self, item, settings, context):
        out = await super().understand(item, settings, context)
        if item.text and "moshi" in item.text.casefold():
            out["semantic"] = {
                **out["semantic"],
                "intent": "research_question",
                "objectives": [item.text],
                "domain_relevance": "IN_DOMAIN",
            }
        return out

    async def text(self, messages, deployment_id=None, settings=None):
        try:
            body = json.loads(messages[-1]["content"])
        except ValueError:
            body = {}
        return {
            "content": "\n\n".join(
                p.get("answer", "") for p in body.get("verified_results", [])
            )
            or "Hello from the deterministic test fixture.",
            "model_identifier": "fixture-text",
            "latency_ms": 0,
        }

    async def select(self, id, *args):
        return {"deployment_id": id}

    async def speech(self, item, capability):
        if capability == "vad":
            self.voice_index += 1
            active = self.voice_index % 6 == 1
            return {
                "result": {"segments": [{"start": 0, "end": 0.5}] if active else []}
            }
        return {
            "events": [
                {"type": "turn", "state": "complete", "confidence": 0.95},
                {"type": "done"},
            ]
        }

    async def discover(self):
        return [
            {
                "deployment_id": "fixture-understanding",
                "model_id": "fixture-model",
                "name": "Deterministic test fixture",
                "capabilities": ["chat"],
                "registry_ready": True,
                "status": "unknown",
                "runtime": "test fixture",
                "modalities": {
                    "inputs": [["text"], ["text", "audio"]],
                    "outputs": ["text"],
                },
            },
            {
                "deployment_id": "fixture-vad",
                "model_id": "fixture-vad-model",
                "name": "Deterministic VAD fixture",
                "capabilities": ["voice_activity_detection"],
                "registry_ready": True,
                "status": "unknown",
                "runtime": "test fixture",
                "modalities": {"inputs": [["audio"]], "outputs": ["speech_intervals"]},
            },
            {
                "deployment_id": "fixture-turn",
                "model_id": "fixture-turn-model",
                "name": "Deterministic turn fixture",
                "capabilities": ["turn_completion"],
                "registry_ready": True,
                "status": "unknown",
                "runtime": "test fixture",
                "modalities": {"inputs": [["audio"]], "outputs": ["turn_signal"]},
            },
        ]


@asynccontextmanager
async def test_lifespan(app):
    with TemporaryDirectory() as directory:
        os.environ["STUDIO_DB"] = directory + "/fixture.sqlite"
        async with lifespan(app):
            app.state.gateway = BrowserFixture()
            app.state.engine.gateway = app.state.gateway
            app.state.agent.responses.gateway = app.state.gateway
            yield


app.router.lifespan_context = test_lifespan
