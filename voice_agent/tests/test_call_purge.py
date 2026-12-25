import json
from types import SimpleNamespace

import fakeredis.aioredis
import pytest
from fastapi import HTTPException
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from redis.exceptions import ConnectionError
from voice_agent.backend.call_purge import purge_calls
from voice_agent.backend.research import initialize
from voice_agent.contracts import Settings
from voice_agent.events.runtime import PREFIX, STREAMS, EventRuntime
from voice_agent.orchestration.task_repository import TaskRepository
from voice_agent.storage import Store


def seed(store, call_id, status="closed"):
    turn_id, trace_id, task_id, request_id = [
        f"{part}-{call_id}" for part in ("turn", "trace", "task", "request")
    ]
    event_id = f"event-{call_id}"
    value = json.dumps({"session_id": call_id, "turn_id": turn_id})
    store.write("INSERT INTO sessions VALUES(?, 'now', ?)", (call_id, status))
    store.write("INSERT INTO call_records VALUES(?, X'0102')", (call_id,))
    store.write(
        "INSERT INTO traces VALUES(?, ?, ?, '{}', '{}', 'now', 'completed')",
        (trace_id, call_id, request_id),
    )
    store.event({"event_id": event_id, "trace_id": trace_id, "turn_id": turn_id})
    store.event(
        {
            "event_id": f"other-{event_id}",
            "trace_id": trace_id,
            "turn_id": f"uncommitted-{call_id}",
        }
    )
    store.write(
        "INSERT INTO turns VALUES(?, ?, ?, 1, ?)", (turn_id, call_id, trace_id, value)
    )
    store.write(
        "INSERT INTO outbox VALUES(?, ?, ?, 'published')", (event_id, turn_id, value)
    )
    store.write(
        "INSERT INTO outbox_delivery(event_id,processed) VALUES(?,1)", (event_id,)
    )
    store.write(
        "INSERT INTO agent_requests VALUES(?, ?, ?, ?, 1, 1, ?)",
        (request_id, event_id, call_id, turn_id, value),
    )
    store.write(
        "INSERT INTO processed_events VALUES(?, ?, 'now')", (event_id, request_id)
    )
    store.write(
        "INSERT INTO task_records VALUES(?, ?, ?, 'complete', ?, ?)",
        (task_id, request_id, call_id, task_id, value),
    )
    store.write("INSERT INTO task_results VALUES(?, ?, ?)", (task_id, task_id, value))
    store.write(
        "INSERT INTO task_lifecycle_events VALUES(?, ?, ?)", (task_id, task_id, value)
    )
    store.write(
        "INSERT INTO agent_session_epochs VALUES(?, 1, ?, 1)", (call_id, turn_id)
    )
    store.write(
        "INSERT INTO response_records VALUES(?, ?, ?, 1, ?)",
        (task_id, request_id, call_id, value),
    )
    store.write("INSERT INTO fixture_runs VALUES(?, 'fixture')", (trace_id,))
    return event_id, task_id, value


async def seed_checkpoints(saver, ids):
    for call_id in ids:
        for thread in (
            f"turn-{call_id}",
            f"uncommitted-{call_id}",
            f"agent:{call_id}:req",
            f"draft:{call_id}:turn",
        ):
            await saver.conn.execute(
                "INSERT INTO checkpoints(thread_id,checkpoint_id) VALUES(?, '1')",
                (thread,),
            )
            await saver.conn.execute(
                """INSERT INTO writes(thread_id,checkpoint_id,task_id,idx,channel)
                VALUES(?,'1','1',0,'test')""",
                (thread,),
            )
    await saver.conn.commit()


@pytest.mark.asyncio
@pytest.mark.parametrize("with_consumer_group", [True, False])
async def test_call_purge_prunes_only_selected_call(tmp_path, with_consumer_group):
    store = Store(tmp_path / "store.sqlite")
    initialize(store)
    store.write(
        "CREATE TABLE call_records(session_id TEXT PRIMARY KEY REFERENCES sessions(id) ON DELETE CASCADE, pcm BLOB)"
    )
    store.write(
        "INSERT INTO audio_fixtures VALUES('fixture','independent fixture','now',1,X'AA','approved')"
    )
    TaskRepository(store)

    def assert_clear(call):
        assert call == "purge"

    agent = SimpleNamespace(
        provisional={"purge": True, "keep": True},
        provisional_epochs={"purge": 1},
        provisional_revisions={"purge": 1},
        last_engagement={"purge": 1},
        request_locks={"request-purge": True, "request-keep": True},
        voice_handoff=SimpleNamespace(clear=lambda call: None),
        clear_voice_draft=assert_clear,
    )
    fake = fakeredis.aioredis.FakeRedis(decode_responses=True)
    runtime = EventRuntime(
        store, agent, lambda: Settings(event_transport="redis"), client=fake
    )
    async with AsyncSqliteSaver.from_conn_string(
        str(tmp_path / "checkpoints.sqlite")
    ) as saver:
        await saver.setup()
        engine = SimpleNamespace(graph=SimpleNamespace(checkpointer=saver), locks={})
        app = SimpleNamespace(
            state=SimpleNamespace(
                store=store,
                agent=agent,
                event_runtime=runtime,
                engine=engine,
                voice_sessions={},
            )
        )
        ids = ("purge", "keep")
        await seed_checkpoints(saver, ids)
        keep_stream_id = None
        for call_id in ids:
            event_id, task_id, value = seed(store, call_id)
            stream_id = await fake.xadd(
                STREAMS["committed_turns"], {"event_id": event_id, "payload": value}
            )
            if call_id == "keep":
                keep_stream_id = stream_id
            await fake.xadd(
                STREAMS["diagnostics"],
                {"payload": json.dumps({"turn": {"session_id": call_id}})},
            )
            await fake.set(PREFIX + f"session:{call_id}:live", "stored")
            await fake.set(PREFIX + f"task:{task_id}:projection", "stored")
        if with_consumer_group:
            await fake.xgroup_create(
                STREAMS["committed_turns"], runtime.group, id="0-0"
            )
            await fake.xreadgroup(
                runtime.group, "old", {STREAMS["committed_turns"]: ">"}
            )

        app.state.voice_sessions["purge"] = True
        with pytest.raises(HTTPException) as error:
            await purge_calls(app, ["purge"])
        assert error.value.status_code == 409
        del app.state.voice_sessions["purge"]
        with pytest.raises(HTTPException) as error:
            await purge_calls(app, ["purge", "unrelated"])
        assert error.value.status_code == 404
        assert len(store.rows("SELECT * FROM call_records")) == 2
        with pytest.MonkeyPatch.context() as patch:

            async def offline(*args, **kwargs):
                raise ConnectionError("temporary Redis outage")

            patch.setattr(fake, "xrange", offline)
            with pytest.raises(HTTPException) as error:
                await purge_calls(app, ["purge"])
            assert error.value.status_code == 503
            assert len(store.rows("SELECT * FROM call_records")) == 2

        assert await purge_calls(app, ["purge"]) == 1
        ids_left = store.rows("SELECT session_id FROM call_records")
        assert ids_left == [{"session_id": "keep"}]
        for table in (
            "sessions",
            "turns",
            "traces",
            "task_records",
            "task_results",
            "task_lifecycle_events",
            "processed_events",
            "agent_requests",
            "agent_session_epochs",
            "response_records",
            "outbox",
            "outbox_delivery",
            "fixture_runs",
        ):
            assert len(store.rows(f"SELECT * FROM {table}")) == 1, table
        assert all(
            r["trace_id"] == "trace-keep"
            for r in store.rows("SELECT trace_id FROM events")
        )
        assert store.rows("SELECT id FROM audio_fixtures") == [{"id": "fixture"}]
        assert not store.rows("PRAGMA foreign_key_check")
        for table in ("writes", "checkpoints"):
            async with saver.conn.execute(f"SELECT thread_id FROM {table}") as cursor:
                rows = await cursor.fetchall()
            assert len(rows) == 4
            assert all("keep" in row[0] for row in rows)

        entries = await fake.xrange(STREAMS["committed_turns"])
        assert [i for i, _ in entries] == [keep_stream_id]
        if with_consumer_group:
            assert (await fake.xpending(STREAMS["committed_turns"], runtime.group))[
                "pending"
            ] == 1
        assert len(await fake.xrange(STREAMS["diagnostics"])) == 1
        assert not await fake.exists(
            PREFIX + "session:purge:live", PREFIX + "task:task-purge:projection"
        )
        assert (
            await fake.exists(
                PREFIX + "session:keep:live", PREFIX + "task:task-keep:projection"
            )
            == 2
        )
        assert agent.provisional == {"keep": True}
        assert agent.request_locks == {"request-keep": True}
    await runtime.close()
    store.db.close()
