"""Deterministic integration checks. No real model-quality claims."""

import asyncio
import json

import pytest
from voice_agent.contracts import Input, Settings
from voice_agent.core import Engine
from voice_agent.events.runtime import EventRuntime
from voice_agent.orchestration.graph import AgentCoordinator
from voice_agent.orchestration.registry import CapabilityRegistry
from voice_agent.plugins.audio_llm_research_demo import DemoPlugin, KnowledgeRepository
from voice_agent.prompts.registry import PromptRegistry
from voice_agent.storage import Store


class Models:
    async def understand(self, item, settings, context):
        return {
            "semantic": {
                "speech_act": "question",
                "intent": "ask",
                "objectives": [
                    item.text or "How does Moshi achieve full-duplex interaction?"
                ],
                "entities": {},
                "parameters": {},
                "constraints": [],
                "dependencies": [],
                "corrections": [],
                "ambiguities": [],
            },
            "model": {"name": "deterministic fixture"},
            "latency_ms": 0,
        }

    async def text(self, messages, deployment_id=None, settings=None):
        content = (
            json.loads(messages[-1]["content"])
            if messages[-1]["content"].startswith("{")
            else {}
        )
        verified = content.get("verified_results", [])
        return {
            "content": "\n\n".join(p.get("answer", "") for p in verified)
            if verified
            else "Hello! I am ready to help.",
            "model_identifier": "deterministic fixture",
            "latency_ms": 0,
        }


@pytest.fixture
def components(tmp_path):
    store = Store(str(tmp_path / "core.sqlite"))
    prompts = PromptRegistry(store)
    knowledge = KnowledgeRepository(tmp_path / "knowledge.sqlite")
    knowledge.import_seed()
    plugin = DemoPlugin(knowledge)
    registry = CapabilityRegistry([plugin])
    models = Models()
    cfg = Settings(event_transport="inprocess", text_deployment_id="test-text")
    engine = Engine(store, models)
    agent = AgentCoordinator(
        store, models, prompts, registry, emit=engine.emit, get_settings=lambda: cfg
    )
    yield store, prompts, knowledge, plugin, registry, models, cfg, engine, agent
    knowledge.close()
    store.db.close()


async def commit(parts, text, sid=None):
    store, _, _, _, _, _, cfg, engine, agent = parts
    sid = sid or store.session()["id"]
    out = await engine.execute(sid, Input(text=text), cfg)
    return out["turn"], await agent.consume(out["turn"], input_text=text)


@pytest.mark.asyncio
async def test_supported_paraphrase_deduplication_and_followup(components):
    turn, out = await commit(
        components, "How can Moshi listen and speak at the same time?"
    )
    assert len(out["tasks"]) == 1 and out["tasks"][0]["status"] == "COMPLETED"
    assert out["results"][0]["result_payload"]["knowledge_key"] == "moshi.duplex"
    assert out["responses"][0]["response_type"] == "GROUNDED_ANSWER"
    duplicate = await components[-1].consume(turn, input_text="same question")
    assert duplicate["tasks"][0]["task_id"] == out["tasks"][0]["task_id"]
    _turn2, follow = await commit(
        components, "What latency did it achieve?", turn["session_id"]
    )
    assert follow["results"][0]["result_payload"]["knowledge_key"] == "moshi.latency"
    assert "not guarantees" in follow["responses"][0]["text_content"]


@pytest.mark.asyncio
async def test_conversation_unsupported_missing_and_plugin_disable(components):
    _, out = await commit(components, "How are you doing?")
    assert (
        not out["tasks"]
        and out["responses"][0]["response_type"] == "GENERAL_CONVERSATION"
    )
    _, unsupported = await commit(components, "Book me a flight to Delhi.")
    assert (
        not unsupported["tasks"]
        and unsupported["responses"][0]["response_type"] == "UNSUPPORTED_REQUEST"
    )
    _, missing = await commit(
        components, "What GPU hardware was used to train SALMONN?"
    )
    assert (
        not missing["tasks"]
        and missing["responses"][0]["response_type"] == "KNOWLEDGE_UNAVAILABLE"
    )
    components[4].set_enabled(components[3].plugin_id, False)
    _, general = await commit(components, "Hello!")
    assert (
        not general["tasks"]
        and general["responses"][0]["response_type"] == "GENERAL_CONVERSATION"
    )


@pytest.mark.asyncio
async def test_two_objectives_and_rejected_uncommitted_input(components):
    _store, _, _, _, _, _models, _cfg, engine, agent = components

    class Two(Models):
        async def understand(self, *args):
            result = await super().understand(*args)
            result["semantic"]["objectives"] = [
                "What is Moshi’s reported latency?",
                "What are Qwen2-Audio interaction modes?",
            ]
            return result

    engine.gateway = Two()
    _, out = await commit(components, "Give me two research facts")
    assert len(out["tasks"]) == 2 and all(
        t["status"] == "COMPLETED" for t in out["tasks"]
    )
    fake = {**out["request"], "turn_id": "not-committed"}
    with pytest.raises(ValueError):
        await agent.consume(fake)


@pytest.mark.asyncio
async def test_grounded_additions_fall_back_and_epochs_suppress_stale(components):
    class Bad(Models):
        async def text(self, *args, **kwargs):
            return {
                "content": "Moshi has 999 billion parameters.",
                "model_identifier": "fixture",
            }

    agent = components[-1]
    agent.responses.gateway = Bad()
    _, out = await commit(components, "How does Moshi achieve full duplex?")
    assert "999" not in out["responses"][0]["text_content"]
    entered = asyncio.Event()
    release = asyncio.Event()

    class Slow(Models):
        async def text(self, *args, **kwargs):
            entered.set()
            await release.wait()
            return {"content": "old text"}

    agent.responses.gateway = Slow()
    store, _, _, _, _, _, cfg, engine, _ = components
    sid = store.session()["id"]
    turn = (await engine.execute(sid, Input(text="Hello"), cfg))["turn"]
    task = asyncio.create_task(agent.consume(turn, input_text="Hello"))
    await asyncio.wait_for(entered.wait(), 1)
    agent.responses.cancel(sid)
    release.set()
    result = await task
    assert result["responses"][0]["response_status"] == "CANCELLED"
    assert not result["responses"][0]["text_content"]


@pytest.mark.asyncio
async def test_explicit_inprocess_transport_and_redis_recovery(components):
    import fakeredis.aioredis

    store, _, _, _, _, _, cfg, engine, agent = components
    fake = fakeredis.aioredis.FakeRedis(decode_responses=True)
    runtime = EventRuntime(store, agent, lambda: cfg, client=fake)
    turn = (
        await engine.execute(
            store.session()["id"],
            Input(text="How does Moshi achieve full duplex?"),
            cfg,
        )
    )["turn"]
    await runtime.tick()
    assert len(agent.repository.list(request_id=turn["request_id"])) == 1
    assert (
        store.rows("SELECT status FROM outbox WHERE turn_id=?", (turn["turn_id"],))[0][
            "status"
        ]
        == "processed_inprocess"
    )
    cfg.event_transport = "redis"

    async def connected():
        return {"connected": True}

    runtime.status = connected
    turn2 = (
        await engine.execute(
            store.session()["id"],
            Input(text="How does Moshi achieve full duplex?"),
            cfg,
        )
    )["turn"]
    await runtime.tick()
    await runtime.tick()
    assert len(agent.repository.list(request_id=turn2["request_id"])) == 1
    await fake.flushall()  # Disposable test server only: simulate Redis restart.
    await runtime.tick()
    assert len(agent.repository.list(request_id=turn2["request_id"])) == 1
    await runtime.close()


def test_catalogue_and_prompt_versions_are_immutable(components):
    _, prompts, knowledge, plugin, _, _, _, _, _ = components
    assert (
        knowledge.metadata()["question_count"] == 22
        and knowledge.metadata()["source_count"] == 11
    )
    assert knowledge.import_seed()["catalogue_version"] == "0.1.0"
    original = prompts.snapshot("general_conversation")
    draft = prompts.draft("general_conversation", "A new concise prompt.", "test")
    assert prompts.snapshot("general_conversation")["version"] == original["version"]
    prompts.activate("general_conversation", draft["version"])
    assert (
        prompts.snapshot("general_conversation")["template"] == "A new concise prompt."
    )
    prompts.activate("general_conversation", original["version"])
    assert prompts.snapshot("general_conversation")["template"] == original["template"]
    assert (
        plugin.match("How does Moshi achieve full duplex?").accepted_key
        == "moshi.duplex"
    )
    assert plugin.match("Book a flight to Delhi").accepted_key is None


def test_concurrent_catalogue_readers_share_one_serialized_connection(components):
    from concurrent.futures import ThreadPoolExecutor

    repository = components[2]

    def read(_):
        assert repository.versions()[0]["question_count"] == 22
        assert repository.entry("moshi.duplex")["answer"]
        return repository.catalogue().catalogue_version

    with ThreadPoolExecutor(max_workers=8) as executor:
        assert set(executor.map(read, range(100))) == {"0.1.0"}


@pytest.mark.asyncio
async def test_prompt_activation_does_not_mutate_inflight_response(components):
    store, prompts, _, _, _, _, cfg, engine, agent = components
    entered = asyncio.Event()
    release = asyncio.Event()

    class Slow(Models):
        async def text(self, messages, **kwargs):
            entered.set()
            await release.wait()
            return {"content": "Hello!", "messages": messages}

    agent.responses.gateway = Slow()
    turn = (await engine.execute(store.session()["id"], Input(text="Hello"), cfg))[
        "turn"
    ]
    task = asyncio.create_task(agent.consume(turn, input_text="Hello"))
    await asyncio.wait_for(entered.wait(), 1)
    draft = prompts.draft(
        "general_conversation", "Changed after request started.", "pinning test"
    )
    prompts.activate("general_conversation", draft["version"])
    release.set()
    response = (await task)["responses"][0]
    assert response["prompt_version"] == "1"
    assert "Changed after" not in json.dumps(response["generation_metadata"])


def test_catalogue_derivation_preserves_seed_and_validates_references(components):
    from voice_agent.plugins.audio_llm_research_demo.catalogue_importer import (
        CatalogueError,
    )
    from voice_agent.plugins.audio_llm_research_demo.knowledge_repository import (
        DerivedCatalogueRequest,
    )

    repository = components[2]
    original = repository.original("0.1.0")
    repository.derive(
        DerivedCatalogueRequest(
            base_version="0.1.0",
            catalogue_version="0.2.0",
            entries={"moshi.duplex": {"answer": "A clearly experimental answer."}},
        )
    )
    assert repository.original("0.1.0") == original
    assert repository.active_version == "0.1.0"
    repository.activate("0.2.0")
    assert repository.entry("moshi.duplex")["experimental"]
    repository.rollback("0.1.0")
    assert (
        repository.entry("moshi.duplex")["answer"] != "A clearly experimental answer."
    )
    invalid = repository.catalogue().model_dump(mode="json")
    invalid["catalogue_version"] = "broken"
    invalid["entries"]["moshi.duplex"]["evidence_refs"][0]["source_id"] = "absent"
    with pytest.raises(CatalogueError):
        repository.import_catalogue(invalid)


def test_optional_engagement_policy_is_rate_limited():
    from voice_agent.response.engagement_policy import EngagementInput, EngagementPolicy

    policy = EngagementPolicy(enabled=True)
    assert (
        policy.decide(EngagementInput(True, 0, "incomplete", 1, model_available=True))
        == "CONTINUE_LISTENING"
    )
    assert (
        policy.decide(EngagementInput(False, 2, "incomplete", 1, model_available=True))
        == "GENERATE_BRIEF_ACKNOWLEDGMENT"
    )
    assert (
        policy.decide(
            EngagementInput(
                False,
                2,
                "incomplete",
                1,
                last_engagement_at=1,
                now=2,
                model_available=True,
            )
        )
        == "WAIT"
    )


@pytest.mark.asyncio
async def test_cancelled_provisional_cannot_reappear_after_graph_returns(components):
    agent = components[-1]
    session = components[0].session()["id"]
    entered, release = asyncio.Event(), asyncio.Event()
    original = agent.graph.ainvoke

    async def delayed(*args, **kwargs):
        entered.set()
        await release.wait()
        return await original(*args, **kwargs)

    agent.graph.ainvoke = delayed
    event = {
        "event_id": "provisional-1",
        "event_type": "PROVISIONAL_UNDERSTANDING_UPDATED",
        "session_id": session,
        "request_id": "draft-request",
        "turn_id": "draft-turn",
        "turn_revision": 1,
        "semantic": {"objectives": ["What is Moshi’s reported latency?"]},
    }
    pending = asyncio.create_task(agent.handle_event(event))
    await asyncio.wait_for(entered.wait(), 1)
    agent.invalidate_provisional(session, "draft-turn", 2)
    release.set()
    assert (await pending)["ignored"] == "invalidated_provisional"
    assert session not in agent.provisional
    assert (await agent.handle_event(event))["ignored"] == "stale_revision"
    assert not agent.repository.list()


@pytest.mark.asyncio
async def test_delayed_outbox_keeps_original_input_epoch(components):
    store, _, _, _, _, _, cfg, engine, agent = components
    sid = store.session()["id"]
    engine.on_input_started = lambda session_id, revision: agent.responses.cancel(
        session_id, turn_revision=revision
    )
    first = (await engine.execute(sid, Input(text="Hello first"), cfg))["turn"]
    second = (await engine.execute(sid, Input(text="Hello second"), cfg))["turn"]
    assert first["response_epoch"] < second["response_epoch"]
    stale = await agent.consume(first, input_text="Hello first")
    assert stale["responses"][0]["delivery_status"] == "CANCELLED_BEFORE_PUBLICATION"
    current = await agent.consume(second, input_text="Hello second")
    assert current["responses"][0]["delivery_status"] == "PUBLISHED_UI"
    assert agent.repository.epoch(sid) == second["response_epoch"]


def test_prompt_rendering_receives_supplied_bounded_context(components):
    prompts = components[1]
    context = {
        "messages": [{"role": "user", "content": "previous same-session question"}]
    }
    composed = prompts.compose("general_conversation", context=context)
    assert composed["variables"]["context"] == context
    assert "previous same-session question" in composed["rendered"]
    assert prompts.compose("general_conversation")["variables"]["context"] == {}


@pytest.mark.asyncio
async def test_worker_recreation_does_not_repeat_completed_task(components):
    turn, original = await commit(components, "What is Moshi’s reported latency?")
    store, _, _, _, registry, models, cfg, _, _ = components
    database_path = store.rows("PRAGMA database_list")[0]["file"]
    recovered_store = Store(database_path)
    try:
        recovered = AgentCoordinator(
            recovered_store,
            models,
            PromptRegistry(recovered_store),
            registry,
            get_settings=lambda: cfg,
        )
        result = await recovered.consume(turn)
        assert result["tasks"][0]["task_id"] == original["tasks"][0]["task_id"]
        assert result["tasks"][0]["attempt_count"] == 1
        assert (
            result["responses"][0]["response_id"]
            == original["responses"][0]["response_id"]
        )
        unrelated_session = recovered_store.session()["id"]
        assert not recovered.responses.context(unrelated_session)["messages"]
        assert not recovered.repository.list(session_id=unrelated_session)
    finally:
        recovered_store.db.close()


def test_store_write_cannot_commit_another_threads_transaction(components):
    import threading
    from concurrent.futures import ThreadPoolExecutor

    store = components[0]
    entered, finished = threading.Event(), threading.Event()

    def competing_write():
        entered.set()
        store.write("INSERT INTO configuration VALUES(902,'{}')")
        finished.set()

    with ThreadPoolExecutor(max_workers=1) as executor:
        with pytest.raises(RuntimeError), store.lock, store.db:
            store.db.execute("INSERT INTO configuration VALUES(901,'{}')")
            future = executor.submit(competing_write)
            assert entered.wait(1)
            assert not finished.wait(0.05)
            raise RuntimeError("Force rollback of authoritative transaction")
        future.result(timeout=1)
    assert not store.rows("SELECT 1 FROM configuration WHERE version=901")
    assert store.rows("SELECT 1 FROM configuration WHERE version=902")


@pytest.mark.asyncio
async def test_voice_proposals_keep_one_draft_and_commit_only_final_turn(components):
    store, *_, agent = components
    sid = store.session()["id"]
    first = agent.apply_voice_proposal(
        sid,
        "draft",
        1,
        2100,
        {"operation": "add", "objective": "How does Moshi work?"},
        0,
    )
    assert first["applied"] == "add"
    current = agent.apply_voice_proposal(
        sid,
        "draft",
        2,
        4000,
        {
            "operation": "revise",
            "objective": "What latency did the original Moshi paper report?",
        },
        1,
    )
    assert current["applied"] == "revise"
    assert current["before"] == first["after"]
    assert current["after"]["draft_id"] == first["after"]["draft_id"]
    assert (
        agent.apply_voice_proposal(
            sid,
            "draft",
            1,
            5000,
            {"operation": "drop"},
            2,
        )
        is None
    )
    assert (
        agent.apply_voice_proposal(
            sid,
            "draft",
            2,
            4000,
            {"operation": "drop"},
            2,
        )
        is None
    )
    assert (
        agent.apply_voice_proposal(
            sid,
            "draft",
            3,
            5000,
            {"operation": "drop"},
            1,
        )
        is None
    )
    repeat = agent.apply_voice_proposal(
        sid,
        "draft",
        2,
        4400,
        {"operation": "add", "objective": "Unexpected duplicate"},
        2,
    )
    assert repeat["applied"] == "no_change"
    assert repeat["after"]["objective"] == current["after"]["objective"]
    assert not store.turns() and not agent.repository.list(session_id=sid)
    turn, result = await commit(components, current["after"]["objective"], sid)
    duplicate = await agent.consume(turn)
    assert len(agent.repository.list(session_id=sid)) == 1
    assert result["tasks"][0]["task_id"] == duplicate["tasks"][0]["task_id"]
    assert result["results"][0]["result_payload"]["knowledge_key"] == "moshi.latency"
    agent.clear_voice_draft(sid)
    assert agent.voice_draft(sid, "draft") is None


def test_voice_draft_drop_does_not_touch_other_sessions(components):
    agent = components[-1]
    a = agent.apply_voice_proposal(
        "a", "t", 1, 1000, {"operation": "add", "objective": "Moshi"}, 0
    )
    agent.apply_voice_proposal(
        "b", "t", 1, 1000, {"operation": "add", "objective": "Mimi"}, 0
    )
    b = agent.apply_voice_proposal(
        "a", "t", 2, 1600, {"operation": "drop"}, a["after"]["version"]
    )
    assert b["applied"] == "drop" and b["after"]["objective"] is None
    assert agent.voice_draft("b", "t")["objective"] == "Mimi"


@pytest.mark.asyncio
async def test_general_voice_followup_uses_chat_history_and_plain_latest_turn(
    components, monkeypatch
):
    from voice_agent.voice import pcm_wav

    store, _, _, _, _, models, cfg, engine, agent = components
    sid = store.session()["id"]
    sent = []

    async def reply(messages, deployment_id=None, settings=None):
        sent.append(messages)
        return {"content": "In practice the measurement was about 200 ms."}

    monkeypatch.setattr(models, "text", reply)
    _, first = await commit(components, "Give me two example numbers.", sid)
    agent.responses.acknowledge(first["responses"][0]["response_id"], sid)
    original = models.understand

    async def understand(item, settings, context):
        result = await original(item, settings, context)
        result["semantic"]["objectives"] = ["What does the second number mean?"]
        return result

    monkeypatch.setattr(models, "understand", understand)
    out = await engine.execute(sid, Input(audio=pcm_wav(bytes(32000))), cfg)
    capture = await agent.consume(out["turn"], input_text="")
    assert capture["responses"][0]["response_type"] == "GENERAL_CONVERSATION"
    assert sent[-1][1:] == [
        {"role": "user", "content": "Give me two example numbers."},
        {
            "role": "assistant",
            "content": "In practice the measurement was about 200 ms.",
        },
        {"role": "user", "content": "What does the second number mean?"},
    ]
    assert "capability_metadata" not in sent[-1][0]["content"]
    assert "Give me two example numbers." not in sent[-1][0]["content"]
    assert capture["responses"][0]["context_snapshot"]["messages"]


@pytest.mark.asyncio
async def test_reported_fact_is_distinct_from_explicit_paper_retrieval(components):
    _, fact = await commit(
        components,
        "Retrieve the information reported in the original Moshi paper regarding latency.",
    )
    payload = fact["results"][0]["result_payload"]
    assert payload["capability_id"] == "research.qa.retrieve"
    assert payload["knowledge_key"] == "moshi.latency"
    assert "200 milliseconds" in fact["responses"][0]["text_content"]
    _, rephrased = await commit(
        components, "Find the reported latency in the original Moshi paper."
    )
    assert rephrased["results"][0]["result_payload"]["knowledge_key"] == "moshi.latency"
    _, paper = await commit(components, "Show me the original Moshi paper.")
    payload = paper["results"][0]["result_payload"]
    assert payload["capability_id"] == "research.paper.retrieve"
    assert "https://arxiv.org/" in paper["responses"][0]["text_content"]
    assert not paper["responses"][0]["text_content"].startswith("{")


@pytest.mark.asyncio
async def test_failed_ui_message_is_not_fed_back_as_assistant_history(
    components, monkeypatch
):
    store, _, _, _, _, models, _, _, agent = components
    sid = store.session()["id"]

    async def fail(*args, **kwargs):
        raise RuntimeError("Synthetic test failure")

    monkeypatch.setattr(models, "text", fail)
    _, first = await commit(components, "What is your favorite color?", sid)
    response = first["responses"][0]
    assert response["response_status"] == "FAILED"
    agent.responses.acknowledge(response["response_id"], sid)
    assert not agent.responses.context(sid)["messages"]


@pytest.mark.asyncio
async def test_clarification_targets_latest_request_not_prior_topic(
    components, monkeypatch
):
    store, _, _, _, _, models, _, _, agent = components
    sid = store.session()["id"]
    _, first = await commit(components, "What does the second number mean?", sid)
    agent.responses.acknowledge(first["responses"][0]["response_id"], sid)
    original = models.understand

    async def ambiguous(item, settings, context):
        out = await original(item, settings, context)
        out["semantic"]["ambiguities"] = ["The term whirly is ambiguous."]
        return out

    async def capture(messages, **kwargs):
        assert messages[-1] == {"role": "user", "content": "Explain whirly."}
        assert "second number" not in json.dumps(messages)
        assert "whirly is ambiguous" in messages[0]["content"]
        return {"content": "What do you mean by whirly?"}

    monkeypatch.setattr(models, "understand", ambiguous)
    monkeypatch.setattr(models, "text", capture)
    _, outcome = await commit(components, "Explain whirly.", sid)
    assert outcome["responses"][0]["response_type"] == "CLARIFICATION"
    assert "whirly" in outcome["responses"][0]["text_content"]


@pytest.mark.asyncio
async def test_two_explicit_questions_combined_by_voice_model_route_independently(
    components,
):
    clip_objective = (
        "How does Moshi achieve full duplex interaction "
        "and what interaction modes does Qwen to audio support?"
    )
    _, out = await commit(components, clip_objective)
    keys = [r["result_payload"]["knowledge_key"] for r in out["results"]]
    assert set(keys) == {"moshi.duplex", "qwen2_audio.modes"}
    assert len(out["tasks"]) == 2
    assert len({t["objective_id"] for t in out["tasks"]}) == 2


def test_compound_question_split_does_not_split_lists_or_retractions():
    from voice_agent.orchestration.selector import _separate_explicit_questions

    for text in [
        "How does Moshi listen and speak at the same time?",
        "How does the first model work? Actually, how does the second model work?",
        "Compare what the first model heard and what the second model heard.",
        "What is the difference between input and output?",
    ]:
        assert _separate_explicit_questions(text) == [text]


@pytest.mark.asyncio
async def test_worker_shutdown_cancellation_preserves_response_for_redelivery(
    components,
):
    store, _, _, _, _, models, cfg, engine, agent = components
    sid = store.session()["id"]
    turn = (await engine.execute(sid, Input(text="Hello"), cfg))["turn"]
    request = agent.repository.begin(turn, "shutdown-test-event")
    request["input_text"] = "Hello"
    entered = asyncio.Event()

    class Slow(Models):
        async def text(self, *args, **kwargs):
            entered.set()
            await asyncio.Event().wait()

    agent.responses.gateway = Slow()
    generation = asyncio.create_task(agent.responses.generate(request, [], []))
    await asyncio.wait_for(entered.wait(), 1)
    generation.cancel()
    with pytest.raises(asyncio.CancelledError):
        await generation
    interrupted = agent.responses.list(request_id=turn["request_id"])[0]
    assert interrupted.response_status == "GENERATING"
    assert interrupted.delivery_status == "GENERATED"
    assert not agent.responses.active
    assert not store.rows(
        "SELECT 1 FROM outbox WHERE payload LIKE '%RESPONSE_COMPLETED%' OR payload LIKE '%RESPONSE_CANCELLED%'"
    )
    agent.responses.gateway = models
    recovered = await agent.responses.generate(request, [], [])
    assert recovered.response_id == interrupted.response_id
    assert recovered.response_status == "COMPLETED"
    assert recovered.delivery_status == "PUBLISHED_UI"


@pytest.mark.asyncio
@pytest.mark.parametrize("transport", ["inprocess", "redis"])
async def test_unexpected_consumer_failure_exhausts_durable_attempt_budget(
    components, transport
):
    import fakeredis.aioredis

    store, _, _, _, _, _, cfg, engine, agent = components
    turn = (await engine.execute(store.session()["id"], Input(text="Hello"), cfg))[
        "turn"
    ]
    calls = 0

    async def fail(*args, **kwargs):
        nonlocal calls
        calls += 1
        raise RuntimeError("Unexpected orchestration failure")

    agent.consume = fail
    cfg.event_transport = transport
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    runtime = EventRuntime(
        store,
        agent,
        lambda: cfg,
        client=redis,
    )

    async def connected():
        return {"connected": True}

    runtime.status = connected
    try:
        for attempt in range(7):
            if transport == "redis" and attempt:
                pending = await redis.xpending_range(
                    "voiceagent:v1:stream:committed_turns", runtime.group, "-", "+", 20
                )
                if pending:
                    await redis.xclaim(
                        "voiceagent:v1:stream:committed_turns",
                        runtime.group,
                        runtime.consumer,
                        min_idle_time=0,
                        message_ids=[row["message_id"] for row in pending],
                        idle=31000,
                    )
            await runtime.tick()
        assert calls == 5
        delivery = store.rows(
            "SELECT d.* FROM outbox_delivery d JOIN outbox o ON o.event_id=d.event_id WHERE o.turn_id=?",
            (turn["turn_id"],),
        )[0]
        assert delivery["attempts"] == 5
        assert delivery["processed"] == 0
        assert delivery["last_error"]
        assert not agent.repository.processed("turn:" + turn["turn_id"] + ":1")
    finally:
        await runtime.close()


@pytest.mark.asyncio
async def test_exhausted_pending_messages_do_not_starve_later_recovery(components):
    import fakeredis.aioredis
    from voice_agent.events.runtime import PREFIX, STREAMS

    store, _, _, _, _, _, cfg, engine, agent = components
    turn = (await engine.execute(store.session()["id"], Input(text="Hello"), cfg))[
        "turn"
    ]
    cfg.event_transport = "redis"
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    runtime = EventRuntime(store, agent, lambda: cfg, client=redis)
    recovered = []
    starts, returned_cursors = [], []
    original_claim = redis.xautoclaim

    async def tracked_claim(*args, **kwargs):
        starts.append(kwargs["start_id"])
        response = await original_claim(*args, **kwargs)
        returned_cursors.append(response[0])
        return response

    redis.xautoclaim = tracked_claim

    async def connected():
        return {"connected": True}

    async def consume(payload):
        recovered.append(payload["sequence"])

    runtime.status, runtime.consume = connected, consume
    stream = STREAMS["committed_turns"]
    await redis.set(PREFIX + "runtime:initialized", "existing server")
    await redis.xgroup_create(stream, runtime.group, id="0-0", mkstream=True)
    ids = []
    try:
        for sequence in range(201):
            event_id = f"crashed-consumer-{sequence}"
            payload = json.dumps({"event_type": "TURN_COMMITTED", "sequence": sequence})
            store.write(
                "INSERT INTO outbox(event_id,turn_id,payload) VALUES(?,?,?)",
                (event_id, turn["turn_id"], payload),
            )
            redis_id = await redis.xadd(
                stream, {"event_id": event_id, "payload": payload}
            )
            ids.append(redis_id)
            store.write(
                "INSERT INTO outbox_delivery(event_id,attempts,redis_id,published_at) VALUES(?,?,?,?)",
                (
                    event_id,
                    5 if sequence < 200 else 0,
                    redis_id,
                    "previous publication",
                ),
            )
        await redis.xreadgroup(
            runtime.group, "crashed-consumer", {stream: ">"}, count=201
        )
        await redis.xclaim(
            stream,
            runtime.group,
            "crashed-consumer",
            min_idle_time=0,
            message_ids=ids,
            idle=31000,
        )
        # Avoid publishing the unrelated original turn during this focused reclaim test.
        store.write(
            "INSERT INTO outbox_delivery(event_id,processed) SELECT event_id,1 FROM outbox WHERE event_id NOT LIKE 'crashed-consumer-%'"
        )
        for _ in range(12):
            await runtime.tick()
        assert recovered == [200]
        assert any(cursor != "0-0" for cursor in returned_cursors)
        assert starts[1:] == returned_cursors[:-1]
        remaining = await redis.xpending(stream, runtime.group)
        assert remaining["pending"] == 200
    finally:
        await runtime.close()


@pytest.mark.asyncio
async def test_progressive_local_lookup_runs_once_and_reuses_on_commit(
    components, monkeypatch
):
    from voice_agent.voice import pcm_wav

    store, _, _, plugin, _, _, cfg, engine, agent = components
    session = store.session()["id"]
    allowed = (plugin.plugin_id, "research.qa.retrieve")
    agent.voice_handoff.allowed = frozenset({allowed})
    calls, emitted = [], []
    execute = plugin.execute

    def observed(*args, **kwargs):
        calls.append(args[1]["knowledge_key"])
        return execute(*args, **kwargs)

    monkeypatch.setattr(plugin, "execute", observed)

    async def snapshot(question, revision=1):
        decisions = agent.selector.select({"objectives": [question]}, "", {})
        return await agent.voice_handoff.prepare(
            session,
            {"draft_id": "draft", "revision": revision},
            {"candidates": [d.model_dump() for d in decisions]},
            lambda: True,
            lambda k, v: emitted.append(k),
        )

    first = await snapshot("What latency did the original Moshi paper report?")
    repeat = await snapshot("What latency did the original Moshi paper report?")
    resumed = await snapshot("What latency did the original Moshi paper report?", 2)
    assert resumed == first
    assert first["status"] == "ready" and first == repeat
    assert calls == ["moshi.latency"]
    assert not store.turns() and not agent.repository.list(session_id=session)
    assert not agent.responses.list()
    corrected = await snapshot("How does Moshi achieve full-duplex interaction?", 2)
    assert corrected["handoff_id"] != first["handoff_id"]
    assert "VOICE_HANDOFF_SUPERSEDED" in emitted
    assert calls == ["moshi.latency", "moshi.duplex"]

    out = await engine.execute(
        session,
        Input(audio=pcm_wav(bytes(32000)), boundary="automatic_turn"),
        cfg,
        revision=2,
        call_draft_id="draft",
    )
    assert out["turn"]["call_draft_id"] == "draft"
    result = await agent.consume(out["turn"])
    assert calls == ["moshi.latency", "moshi.duplex"]
    assert (
        len(result["tasks"]) == len(result["results"]) == len(result["responses"]) == 1
    )
    assert result["results"][0]["result_payload"]["knowledge_key"] == "moshi.duplex"


@pytest.mark.asyncio
async def test_progressive_handoff_rejects_stale_result_and_unapproved_route(
    components, monkeypatch
):
    store, _, _, plugin, _, _, _, _, agent = components
    session = store.session()["id"]
    agent.voice_handoff.allowed = frozenset(
        {(plugin.plugin_id, "research.qa.retrieve")}
    )
    valid = True
    calls, emitted = [], []
    execute = plugin.execute

    def observed(*args, **kwargs):
        nonlocal valid
        calls.append(args[0])
        valid = False
        return execute(*args, **kwargs)

    monkeypatch.setattr(plugin, "execute", observed)

    async def snapshot(question):
        ds = agent.selector.select({"objectives": [question]}, "", {})
        return await agent.voice_handoff.prepare(
            session,
            {"draft_id": "draft", "revision": 1},
            {"candidates": [d.model_dump() for d in ds]},
            lambda: valid,
            lambda k, v: emitted.append(k),
        )

    assert await snapshot("Book a flight") is None
    assert not calls
    assert await snapshot("How does Moshi achieve full-duplex interaction?") is None
    assert emitted == ["VOICE_HANDOFF_STARTED"]
    assert agent.voice_handoff.status(session, "draft") is None
    assert not agent.repository.list(session_id=session)


@pytest.mark.asyncio
async def test_progressive_handoff_is_not_consumed_by_another_draft(
    components, monkeypatch
):
    from voice_agent.voice import pcm_wav

    store, _, _, plugin, _, _, cfg, engine, agent = components
    session = store.session()["id"]
    agent.voice_handoff.allowed = frozenset(
        {(plugin.plugin_id, "research.qa.retrieve")}
    )
    calls = []
    execute = plugin.execute

    def observed(*args, **kwargs):
        calls.append(args[1]["knowledge_key"])
        return execute(*args, **kwargs)

    monkeypatch.setattr(plugin, "execute", observed)
    decisions = agent.selector.select(
        {"objectives": ["How does Moshi achieve full-duplex interaction?"]}, "", {}
    )
    ready = await agent.voice_handoff.prepare(
        session,
        {"draft_id": "new-call-draft", "revision": 1},
        {"candidates": [decision.model_dump() for decision in decisions]},
        lambda: True,
        lambda *_: None,
    )
    assert ready["status"] == "ready"
    # A delayed outbox turn can share a session and revision with a new call.
    # The identical read-only result does not grant it ownership of that draft.
    committed = await engine.execute(
        session,
        Input(audio=pcm_wav(bytes(32000)), boundary="automatic_turn"),
        cfg,
        revision=1,
        call_draft_id="previous-call-draft",
    )
    await agent.consume(committed["turn"])
    assert calls == ["moshi.duplex", "moshi.duplex"]
    assert agent.voice_handoff.status(session, "new-call-draft")["status"] == "ready"
