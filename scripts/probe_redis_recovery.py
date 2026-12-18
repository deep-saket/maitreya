"""Exercise real Redis crash recovery with a disposable container; no model calls."""

import asyncio
import json
import os
import socket
import subprocess
import tempfile
import uuid
from pathlib import Path

import httpx
from fastapi import FastAPI
from voice_agent.backend.inspection_api import router
from voice_agent.contracts import Input, Settings
from voice_agent.core import Engine
from voice_agent.events.runtime import PREFIX, STREAMS, EventRuntime
from voice_agent.orchestration.graph import AgentCoordinator
from voice_agent.orchestration.registry import CapabilityRegistry
from voice_agent.plugins.audio_llm_research_demo import DemoPlugin, KnowledgeRepository
from voice_agent.prompts.registry import PromptRegistry
from voice_agent.storage import Store


class DeterministicGateway:
    async def understand(self, item, settings, context):
        return {
            "semantic": {
                "intent": "ask",
                "speech_act": "question",
                "objectives": [item.text],
                "entities": {},
                "parameters": {},
                "constraints": [],
                "dependencies": [],
                "corrections": [],
                "ambiguities": [],
            },
            "model": {"name": "deterministic test fixture"},
            "latency_ms": 0,
        }

    async def text(self, messages, deployment_id=None, settings=None):
        return {"content": "Synthetic reply", "model_identifier": "fixture"}


def docker(*args, check=True):
    return subprocess.run(
        ["docker", *args], check=check, capture_output=True, text=True, timeout=40
    )


async def wait_redis(runtime):
    for _ in range(40):
        ready = await runtime.status()
        if ready["connected"]:
            return ready
        await asyncio.sleep(0.15)
    raise RuntimeError("Disposable Redis never became reachable.")


async def probe(root):
    # Ask the OS for an unused local port; Docker alone can bind, and only to loopback.
    with socket.socket() as reserve:
        reserve.bind(("127.0.0.1", 0))
        port = reserve.getsockname()[1]
    assert port != 6379
    name = "maitreya-redis-probe-" + uuid.uuid4().hex[:12]
    os.environ["STUDIO_REDIS_URL"] = f"redis://127.0.0.1:{port}/0"
    store = Store(str(root / "probe.sqlite"))
    kb = KnowledgeRepository(str(root / "knowledge.sqlite"))
    kb.import_seed()
    prompts = PromptRegistry(store)
    settings = Settings(event_transport="redis")
    gateway = DeterministicGateway()
    engine = Engine(store, gateway)
    agent = AgentCoordinator(
        store,
        gateway,
        prompts,
        CapabilityRegistry([DemoPlugin(kb)]),
        emit=engine.emit,
        get_settings=lambda: settings,
    )
    engine.on_input_started = lambda sid, rev: agent.responses.cancel(
        sid, turn_revision=rev
    )
    runtime = EventRuntime(store, agent, lambda: settings)
    app = FastAPI()
    app.state.store = store
    app.state.event_runtime = runtime
    app.include_router(router)
    stream = STREAMS["committed_turns"]

    def boot():
        docker(
            "run",
            "-d",
            "--pull",
            "never",
            "--name",
            name,
            "-p",
            f"127.0.0.1:{port}:6379",
            "redis:7.4-alpine",
            "redis-server",
            "--save",
            "",
            "--appendonly",
            "no",
        )

    def remove():
        docker("rm", "-f", "-v", name, check=False)

    async def commit(sid, text):
        outcome = await engine.execute(sid, Input(text=text), settings)
        assert not outcome.get("error"), outcome.get("error")
        return outcome["turn"]

    def local_delivery(turn):
        return store.rows(
            "SELECT o.event_id, d.redis_id, d.processed FROM outbox o "
            "LEFT JOIN outbox_delivery d USING (event_id) WHERE o.turn_id=? "
            "AND json_type(o.payload, '$.semantic')='object'",
            (turn["turn_id"],),
        )[0]

    def evidence(turn):
        tasks = agent.repository.list(request_id=turn["request_id"])
        replies = agent.responses.list(request_id=turn["request_id"])
        return (
            [(task.task_id, task.attempt_count) for task in tasks],
            [(reply.response_id, reply.delivery_status) for reply in replies],
        )

    async def publish_without_consume(turn):
        # Publish a genuine committed outbox payload to Redis, then arrange for an
        # intentionally abandoned consumer to receive it without acknowledgment.
        row = local_delivery(turn)
        payload = store.rows(
            "SELECT payload FROM outbox WHERE event_id=?", (row["event_id"],)
        )[0]["payload"]
        fields = {
            "event_id": row["event_id"],
            "event_type": "TURN_COMMITTED",
            "payload": payload,
        }
        message_id = await runtime.client.xadd(stream, fields)
        store.write(
            "INSERT INTO outbox_delivery(event_id, redis_id) VALUES(?,?)",
            (row["event_id"], message_id),
        )
        await runtime.client.xreadgroup(
            runtime.group, "abandoned-probe", {stream: ">"}, count=1
        )
        return message_id, fields

    try:
        boot()
        ready = await wait_redis(runtime)
        await runtime.tick()
        sid = store.session()["id"]
        first = await commit(sid, "What latency did the original Moshi paper report?")
        pending_id, fields = await publish_without_consume(first)
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://probe"
        ) as client:
            stream_view = (await client.get("/api/v1/redis/streams")).json()["streams"]
            observed = next(s for s in stream_view if s["key"] == stream)
            assert observed["pending"][0]["summary"]["pending"] == 1
            # Set a 31-second delivery age without slowing the probe down; the
            # real runtime must use its actual XAUTOCLAIM / XACK path.
            await runtime.client.xclaim(
                stream, runtime.group, "abandoned-probe", 0, [pending_id], idle=31000
            )
            await runtime.tick()
            tasks, replies = original = evidence(first)
            assert len(tasks) == len(replies) == 1 and tasks[0][1] == 1
            assert replies[0][1] == "PUBLISHED_UI"
            assert (await runtime.client.xpending(stream, runtime.group))[
                "pending"
            ] == 0
            await runtime.client.xadd(stream, fields)
            await runtime.tick()
            assert evidence(first) == original, (
                "duplicate delivery changed durable state"
            )

            stale = await commit(sid, "How does Moshi achieve full duplex?")
            await publish_without_consume(stale)
            remove()
            status = (await client.get("/api/v1/redis/status")).json()
            assert status["connected"] is False
            assert "SQLite" in status["error"]
            assert (await client.get("/api/v1/redis/streams")).json()[
                "error"
            ] == "Redis unavailable."
            current = await commit(sid, "What are Qwen2-Audio’s interaction modes?")
            await runtime.tick()
            assert local_delivery(stale)["processed"] == 0
            assert local_delivery(current)["processed"] is None
            assert evidence(current) == ([], []), (
                "unexpected silent in-process fallback"
            )

            boot()
            await wait_redis(runtime)
            for _ in range(4):
                await runtime.tick()
            assert local_delivery(stale)["processed"] == 1
            assert local_delivery(current)["processed"] == 1
            assert evidence(first) == original
            for turn, expected in [
                (stale, "CANCELLED_BEFORE_PUBLICATION"),
                (current, "PUBLISHED_UI"),
            ]:
                tasks, replies = evidence(turn)
                assert len(tasks) == len(replies) == 1 and tasks[0][1] == 1
                assert replies[0][1] == expected
            view = (
                await client.get(
                    "/api/v1/redis/keys", params={"prefix": PREFIX + "task:"}
                )
            ).json()
            assert len(view["keys"]) == 3
            assert all(
                key["value"]["source_of_truth"] == "SQLite" for key in view["keys"]
            )
            assert (
                await client.get("/api/v1/redis/keys", params={"prefix": "unrelated:"})
            ).status_code == 422
            stream_view = (await client.get("/api/v1/redis/streams")).json()["streams"]
            observed = next(s for s in stream_view if s["key"] == stream)
            assert observed["pending"][0]["summary"]["pending"] == 0
            # Restart with no pending outbox rows. The inspector must not
            # regress to the oldest turn when rebuilding a per-session key.
            remove()
            boot()
            await wait_redis(runtime)
            await runtime.tick()
            session_view = (
                await client.get(
                    "/api/v1/redis/keys",
                    params={"prefix": PREFIX + f"session:{sid}:"},
                )
            ).json()
            latest_turn_ids = {
                key["key"].rsplit(":", 1)[1]: key["value"]["value"]["turn_id"]
                for key in session_view["keys"]
                if key["key"].endswith((":response", ":understanding"))
            }
            assert latest_turn_ids == {
                "response": current["turn_id"],
                "understanding": current["turn_id"],
            }, (
                f"Inspector stale projections: {latest_turn_ids}; expected {current['turn_id']}"
            )
        print(
            json.dumps(
                {
                    "redis_version": ready["version"],
                    "reclaimed_abandoned_entry": True,
                    "duplicates_created": 0,
                    "live_redis_removed_and_recreated": True,
                    "offline_commits_recovered": 2,
                    "stale_reply_cancelled": True,
                    "latest_reply_published": True,
                    "restored_visible_task_projections": len(view["keys"]),
                    "latest_session_projections_restored": True,
                    "production_services_untouched": True,
                    "model_inference": False,
                },
                indent=2,
            )
        )
    finally:
        await runtime.close()
        remove()
        kb.close()
        store.db.close()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="maitreya-redis-probe-") as path:
        asyncio.run(probe(Path(path)))
