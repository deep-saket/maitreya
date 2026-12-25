import asyncio

import pytest
from test_core import FixtureGateway
from voice_agent.contracts import Input, Settings
from voice_agent.core import Engine
from voice_agent.storage import Store
from voice_agent.voice import VoiceController


class VoiceFixture(FixtureGateway):
    def __init__(self):
        self.speech_windows = [True, False, False, True, False, False] + [False] * 8

    async def speech(self, item, capability):
        if capability == "vad":
            active = self.speech_windows.pop(0) if self.speech_windows else False
            return {
                "result": {"segments": [{"start": 0, "end": 0.5}] if active else []}
            }
        return {
            "events": [
                {"type": "turn", "state": "complete", "confidence": 0.9},
                {"type": "done"},
            ]
        }


@pytest.mark.asyncio
async def test_continuous_two_turns_and_simulated_bargein(tmp_path):
    s = Store(str(tmp_path / "voice.db"))
    g = VoiceFixture()
    e = Engine(s, g)
    messages = []

    async def send(m):
        messages.append(m)

    controller = VoiceController(
        e, g, s.session()["id"], Settings(), "vad", "turn", "understanding", send
    )
    controller.playback_simulated = True
    task = asyncio.create_task(controller.run())
    try:
        for window in range(6):
            for _ in range(12):
                controller.enqueue(b"\x01\x00" * (1280 // 2))
            controller.enqueue(b"\x01\x00" * (640 // 2))
            for _ in range(10):
                await asyncio.sleep(0)
            if window in (2, 5):
                expected = 1 if window == 2 else 2
                for _ in range(100):
                    if len(s.turns()) >= expected:
                        break
                    await asyncio.sleep(0.001)
        for _ in range(100):
            if len(s.turns()) >= 2:
                break
            await asyncio.sleep(0.001)
        assert len(s.turns()) == 2
        assert all(t["boundary"] == "automatic_turn" for t in s.turns())
        assert any(m.get("event_type") == "SIMULATED_BARGE_IN" for m in messages)
        assert all(not t["audio_retained"] for t in s.turns())
    finally:
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        s.db.close()


@pytest.mark.asyncio
async def test_revision_guard_rejects_commit(tmp_path):
    s = Store(str(tmp_path / "guard.db"))
    engine = Engine(s, FixtureGateway())
    result = await engine.execute(
        s.session()["id"], Input(text="test"), Settings(), guard=lambda: False
    )
    assert result["error"] and not s.turns()
    s.db.close()


@pytest.mark.asyncio
async def test_bounded_queue_aborts_instead_of_dropping(tmp_path):
    s = Store(str(tmp_path / "bound.db"))
    g = VoiceFixture()
    e = Engine(s, g)

    async def send(m):
        pass

    c = VoiceController(
        e, g, s.session()["id"], Settings(), "vad", "turn", "model", send
    )
    for _ in range(100):
        c.enqueue(b"\x01\x00" * (1280 // 2))
    with pytest.raises(ValueError, match="fell behind"):
        c.enqueue(b"\x01\x00" * (1280 // 2))
    await c.close()
    assert not c.active and c.queue.empty()
    s.db.close()


@pytest.mark.asyncio
async def test_speech_resumption_cancels_uncommitted_inference(tmp_path):
    entered = asyncio.Event()

    class Slow(VoiceFixture):
        async def understand(self, *args):
            entered.set()
            await asyncio.Event().wait()

    store = Store(str(tmp_path / "resume.db"))
    gateway = Slow()
    engine = Engine(store, gateway)

    async def send(message):
        pass

    controller = VoiceController(
        engine,
        gateway,
        store.session()["id"],
        Settings(),
        "vad",
        "turn",
        "understanding",
        send,
    )
    task = asyncio.create_task(controller.finalize(bytes(32000), 0))
    controller.pending = task
    await asyncio.wait_for(entered.wait(), 1)
    await controller.invalidate()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert not store.turns()
    assert any(e["event_type"] == "REVISION_INVALIDATED" for e in store.events())
    assert (
        store.rows("SELECT COUNT(*) n FROM traces WHERE status='aborted'")[0]["n"] == 1
    )
    await controller.close()
    store.db.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("confirmed", [True, False, None])
@pytest.mark.parametrize("acoustic", ["uncertain", "disconnect", "timeout"])
async def test_long_quiet_pause_is_bounded_and_requires_semantic_confirmation(
    tmp_path, confirmed, acoustic, monkeypatch
):
    from voice_agent.foundation import RealtimeWorkerUnavailable

    if acoustic == "timeout":
        monkeypatch.setattr("voice_agent.voice.ACOUSTIC_CHECK_TIMEOUT_SECONDS", 0.01)

    class Uncertain(VoiceFixture):
        checks = 0
        confirmation_calls = 0

        async def speech(self, item, capability):
            if capability == "vad":
                return await super().speech(item, capability)
            self.checks += 1
            if acoustic == "disconnect":
                raise RealtimeWorkerUnavailable("worker 1011")
            if acoustic == "timeout":
                await asyncio.Event().wait()
            return {
                "events": [{"type": "turn", "state": "complete", "confidence": 0.48}]
            }

        async def understand(self, *args, profile_override=None):
            assert profile_override == "module1_pause_confirmation"
            self.confirmation_calls += 1
            result = await super().understand(*args)
            if confirmed is not None:
                result["semantic"]["understanding_status"] = (
                    "FINAL" if confirmed else "PROVISIONAL"
                )
            return result

    store = Store(str(tmp_path / "held.sqlite"))
    g = Uncertain()
    g.speech_windows = [True] + [False] * 80
    msgs = []

    async def send(m):
        msgs.append(m)

    sid = store.session()["id"]
    c = VoiceController(
        Engine(store, g), g, sid, Settings(), "vad", "turn", "understanding", send
    )
    loop = asyncio.create_task(c.run())
    try:
        async with asyncio.timeout(5):
            for index in range(75):
                for _ in range(12):
                    c.enqueue(b"\x01\x00" * (1280 // 2))
                c.enqueue(b"\x01\x00" * (640 // 2))
                while c.analyzed_bytes < (index + 1) * 16000:
                    await asyncio.sleep(0)
        assert not loop.done() and len(c.active) < 5 * 32000
        if acoustic == "timeout":
            async with asyncio.timeout(1):
                while c.pending is not None and not c.pending.done():
                    await asyncio.sleep(0.005)
                # A silence tick processes the scheduled fallback after timeout.
                for _ in range(12):
                    c.enqueue(b"\x01\x00" * (1280 // 2))
                c.enqueue(b"\x01\x00" * (640 // 2))
                while g.confirmation_calls == 0 or not c.pending.done():
                    await asyncio.sleep(0.005)
        assert g.checks == 1 and g.confirmation_calls == 1
        assert any(m.get("event_type") == "TURN_CHECK_UNAVAILABLE" for m in msgs) == (
            acoustic != "uncertain"
        )
        assert not any(m.get("type") == "error" for m in msgs)
        assert len(store.turns(sid)) == int(confirmed is True)
        assert any(
            m.get("event_type") == "SILENCE_CONFIRMATION_REQUESTED" for m in msgs
        )
        assert any(
            m.get("event_type") == "SILENCE_CONFIRMATION_HELD" for m in msgs
        ) == (confirmed is not True)
    finally:
        loop.cancel()
        with pytest.raises(asyncio.CancelledError):
            await loop
        store.db.close()


@pytest.mark.asyncio
async def test_speech_resumption_invalidates_running_silence_confirmation(tmp_path):
    entered = asyncio.Event()

    class Slow(VoiceFixture):
        async def understand(self, *args, profile_override=None):
            assert profile_override == "module1_pause_confirmation"
            entered.set()
            await asyncio.Event().wait()

    store = Store(str(tmp_path / "resume-pause.sqlite"))
    g = Slow()

    async def send(m):
        pass

    sid = store.session()["id"]
    c = VoiceController(
        Engine(store, g), g, sid, Settings(), "vad", "turn", "understanding", send
    )
    c.pending = asyncio.create_task(
        c.finalize(bytes(32000), 0, pause_confirmation=True)
    )
    await asyncio.wait_for(entered.wait(), 1)
    await c.invalidate()
    with pytest.raises(asyncio.CancelledError):
        await c.pending
    assert not store.turns(sid)
    await c.close()
    store.db.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("overflows", [False, True])
async def test_turn_limit_preserves_microphone_without_committing_tail(
    tmp_path, overflows
):
    class Counting(VoiceFixture):
        def __init__(self):
            super().__init__()
            self.lengths = []

        async def understand(self, item, settings, context):
            from voice_agent.foundation import validate_audio

            self.lengths.append(validate_audio(item.audio)[1])
            return await super().understand(item, settings, context)

    store = Store(str(tmp_path / "turn-limit.sqlite"))
    g = Counting()
    g.speech_windows = (
        [True] * 13 + [False] * 3 + [True] + [False] * 5
        if overflows
        else [True] * 10 + [False] * 5
    )
    events = []

    async def send(m):
        events.append(m)

    sid = store.session()["id"]
    controller = VoiceController(
        Engine(store, g),
        g,
        sid,
        Settings(max_audio_seconds=5),
        "vad",
        "detector",
        "understanding",
        send,
    )
    run = asyncio.create_task(controller.run())
    try:
        async with asyncio.timeout(5):
            for i in range(len(g.speech_windows)):
                # Distinct windows at the real analysis rate; no partial words
                # from the discarded segment may reach the semantic worker.
                for size in [1280] * 12 + [640]:
                    controller.enqueue(b"\x01\x00" * (size // 2))
                while controller.analyzed_bytes < (i + 1) * 16000:
                    if run.done():
                        await run
                    await asyncio.sleep(0)
            assert controller.pending is not None
            await controller.pending
        assert len(store.turns(sid)) == 1
        assert not run.done() and not controller.closed
        types = [e.get("event_type") for e in events]
        assert types.count("TURN_ABORTED") == int(overflows)
        assert types.count("LISTENING_REARMED") == int(overflows)
        assert g.lengths == ([1.75] if overflows else [5.0])
    finally:
        run.cancel()
        with pytest.raises(asyncio.CancelledError):
            await run
        store.db.close()


@pytest.mark.asyncio
async def test_confident_detector_does_not_discard_semantically_unfinished_audio(
    tmp_path,
):
    class Semantics(VoiceFixture):
        def __init__(self):
            super().__init__()
            self.input_seconds = []

        async def understand(self, item, settings, context):
            from voice_agent.foundation import validate_audio

            self.input_seconds.append(validate_audio(item.audio)[1])
            out = await super().understand(item, settings, context)
            if len(self.input_seconds) == 1:
                # Even a contradictory FINAL flag must not override this speech act.
                out["semantic"]["speech_act"] = "thinking pause"
                out["semantic"]["understanding_status"] = "FINAL"
            return out

    store = Store(str(tmp_path / "held-after-acoustic.sqlite"))
    g = Semantics()
    g.speech_windows = [True] + [False] * 7 + [True] + [False] * 4
    messages = []

    async def send(m):
        messages.append(m)

    sid = store.session()["id"]
    controller = VoiceController(
        Engine(store, g), g, sid, Settings(), "vad", "acoustic", "gemma", send
    )
    run = asyncio.create_task(controller.run())
    try:
        async with asyncio.timeout(5):
            for i in range(len(g.speech_windows)):
                for size in [1280] * 12 + [640]:
                    controller.enqueue(b"\x01\x00" * (size // 2))
                while controller.analyzed_bytes < (i + 1) * 16000:
                    if run.done():
                        await run
                    await asyncio.sleep(0)
                if i == 2:
                    assert controller.pending is not None
                    await controller.pending
                    assert not store.turns(sid)
                if i == 7:
                    assert len(g.input_seconds) == 1
            assert controller.pending is not None
            await controller.pending
        assert len(store.turns(sid)) == 1
        assert len(g.input_seconds) == 2
        assert g.input_seconds[-1] > g.input_seconds[0]
        assert any(
            m.get("event_type") == "SEMANTIC_UNDERSTANDING_HELD" for m in messages
        )
        assert not any(m.get("type") == "error" for m in messages)
    finally:
        run.cancel()
        with pytest.raises(asyncio.CancelledError):
            await run
        store.db.close()


@pytest.mark.asyncio
async def test_digital_silence_skips_vad_without_dropping_nonzero_pcm(tmp_path):
    class NoSpeech(VoiceFixture):
        def __init__(self):
            super().__init__()
            self.calls = 0

        async def speech(self, item, capability):
            assert capability == "vad"
            self.calls += 1
            return {"result": {"segments": []}}

    store = Store(str(tmp_path / "silence-short-circuit.sqlite"))
    gateway = NoSpeech()
    sent = []

    async def send(message):
        sent.append(message)

    sid = store.session()["id"]
    c = VoiceController(
        Engine(store, gateway), gateway, sid, Settings(), "vad", "turn", "gemma", send
    )
    loop = asyncio.create_task(c.run())
    try:
        async with asyncio.timeout(4):
            for i in range(20):
                for size in [1280] * 12 + [640]:
                    c.enqueue(bytes(size) if i < 19 else b"\x01\x00" * (size // 2))
                while c.analyzed_bytes < (i + 1) * 16000:
                    await asyncio.sleep(0)
        assert gateway.calls == 1
        assert c.analyzed_bytes == c.received_bytes == 320000
        kinds = [
            m["detection_source"] for m in sent if m.get("event_type") == "VAD_WINDOW"
        ]
        assert kinds == ["digital_silence"] * 19 + ["foundation_vad"]
        assert not store.turns(sid)
        assert not loop.done()
    finally:
        loop.cancel()
        with pytest.raises(asyncio.CancelledError):
            await loop
        store.db.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("pause_confirmation", [False, True])
async def test_unresolved_spoken_reference_requests_clarification_without_commit(
    tmp_path,
    pause_confirmation,
):
    class Unresolved(VoiceFixture):
        async def understand(self, *args, **kwargs):
            out = await super().understand(*args)
            out["semantic"].update(
                speech_act="question",
                intent="Ask about latency",
                objectives=["What is its latency?"],
                ambiguities=[],
                understanding_status="PROVISIONAL",
            )
            return out

    store = Store(str(tmp_path / "unresolved-reference.sqlite"))
    g = Unresolved()
    sent = []

    async def send(message):
        sent.append(message)

    sid = store.session()["id"]
    c = VoiceController(
        Engine(store, g), g, sid, Settings(), "vad", "turn", "gemma", send
    )
    c.active.extend(b"\x01\x00" * 16000)
    try:
        await c.finalize(
            bytes(c.active), c.revision, pause_confirmation=pause_confirmation
        )
        clarification = next(
            m for m in sent if m.get("event_type") == "VOICE_CLARIFICATION_NEEDED"
        )
        assert clarification["text"] == "Which model, paper, or topic do you mean?"
        assert clarification["turn_committed"] is False
        assert not store.turns(sid) and not store.rows("SELECT * FROM outbox")
        assert c.active and not c.closed
    finally:
        await c.close()
        store.db.close()


@pytest.mark.asyncio
async def test_vad_backlog_batches_contiguous_pcm_but_preserves_window_order(tmp_path):
    class BatchVAD(VoiceFixture):
        def __init__(self):
            super().__init__()
            self.clip_seconds = []

        async def speech(self, item, capability):
            from voice_agent.foundation import validate_audio

            assert capability == "vad"
            self.clip_seconds.append(validate_audio(item.audio)[1])
            return {"result": {"segments": [{"start": 0.52, "end": 0.91}]}}

    store = Store(str(tmp_path / "vad-batch.sqlite"))
    g = BatchVAD()
    sent = []

    async def send(message):
        sent.append(message)

    sid = store.session()["id"]
    c = VoiceController(
        Engine(store, g), g, sid, Settings(), "vad", "turn", "gemma", send
    )
    for _ in range(3):
        for size in [1280] * 12 + [640]:
            c.enqueue(b"\x01\x00" * (size // 2))
    loop = asyncio.create_task(c.run())
    try:
        async with asyncio.timeout(4):
            while c.analyzed_bytes != c.received_bytes:
                if loop.done():
                    await loop
                await asyncio.sleep(0)
        assert g.clip_seconds == [1.5]
        windows = [m for m in sent if m.get("event_type") == "VAD_WINDOW"]
        assert [m["speech_activity"] for m in windows] == [False, True, False]
        assert [m["vad_batch_windows"] for m in windows] == [3, 3, 3]
        assert windows[1]["segments"][0]["start"] == pytest.approx(0.02)
        assert windows[1]["segments"][0]["end"] == pytest.approx(0.41)
        assert c.analyzed_bytes == c.received_bytes == 48000
    finally:
        loop.cancel()
        with pytest.raises(asyncio.CancelledError):
            await loop
        store.db.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("transport_failure", [False, True])
async def test_resumed_slice_only_checked_after_explicit_combined_clip_hold(
    tmp_path, transport_failure
):
    class Combined(VoiceFixture):
        def __init__(self):
            super().__init__()
            self.durations = []

        async def understand(self, item, settings, context, profile_override=None):
            from voice_agent.foundation import GatewayError, validate_audio

            assert profile_override == (
                "module1_pause_confirmation" if not self.durations else None
            )
            self.durations.append(validate_audio(item.audio)[1])
            if transport_failure:
                raise GatewayError("No connection")
            out = await super().understand(item, settings, context)
            if len(self.durations) == 1:
                out["semantic"]["understanding_status"] = "PROVISIONAL"
                out["semantic"]["objectives"] = []
            else:
                out["semantic"]["understanding_status"] = "FINAL"
            return out

    store = Store(str(tmp_path / "resumed-tail.sqlite"))
    g = Combined()
    msgs = []

    async def send(m):
        msgs.append(m)

    sid = store.session()["id"]
    c = VoiceController(
        Engine(store, g), g, sid, Settings(), "vad", "turn", "gemma", send
    )
    c.active.extend(bytes(128000))
    c.latest_resume_offset = 64000
    try:
        await c.finalize(bytes(c.active), c.revision, pause_confirmation=True)
        assert g.durations == ([4] if transport_failure else [4, 2])
        turns = store.turns(sid)
        assert len(turns) == int(not transport_failure)
        if turns:
            assert turns[0]["audio_duration"] == 2
        assert any(
            m.get("event_type") == "RESUMED_SPEECH_CONFIRMATION_REQUESTED" for m in msgs
        ) == (not transport_failure)
    finally:
        await c.close()
        store.db.close()


@pytest.mark.asyncio
async def test_final_voice_timeout_rearms_without_commit_or_automatic_retry(
    tmp_path, monkeypatch
):
    from voice_agent import core

    monkeypatch.setattr(core, "AUTOMATIC_VOICE_INFERENCE_SECONDS", 0.01)

    class SlowOnce(VoiceFixture):
        calls = 0
        cancelled = False

        async def understand(self, *args, **kwargs):
            self.calls += 1
            if self.calls == 1:
                try:
                    await asyncio.Event().wait()
                finally:
                    self.cancelled = True
            return await super().understand(*args, **kwargs)

    store = Store(str(tmp_path / "final-timeout.db"))
    gateway = SlowOnce()
    sent = []

    async def send(message):
        sent.append(message)

    sid = store.session()["id"]
    c = VoiceController(
        Engine(store, gateway), gateway, sid, Settings(), "vad", "turn", "gemma", send
    )
    audio = bytes(32000)
    try:
        c.active.extend(audio)
        await c.finalize(audio, c.revision)
        assert gateway.cancelled and gateway.calls == 1
        assert not store.turns(sid) and not c.active and not c.closed
        assert any(m.get("event_type") == "VOICE_FINAL_TIMEOUT" for m in sent)
        c.revision += 1
        c.active.extend(audio)
        await c.finalize(audio, c.revision)
        assert gateway.calls == 2 and len(store.turns(sid)) == 1
    finally:
        await c.close()
        store.db.close()


@pytest.mark.asyncio
async def test_dangling_comparison_stays_uncommitted_even_when_model_calls_it_complete(
    tmp_path,
):
    class Premature(VoiceFixture):
        async def understand(self, *args):
            out = await super().understand(*args)
            out["semantic"].update(
                speech_act="question", objectives=["Can you compare Moshi with?"]
            )
            return out

    store = Store(str(tmp_path / "unfinished.db"))
    gateway = Premature()
    events = []

    async def send(event):
        events.append(event)

    sid = store.session()["id"]
    c = VoiceController(
        Engine(store, gateway), gateway, sid, Settings(), "vad", "turn", "gemma", send
    )
    try:
        c.active.extend(bytes(32000))
        await c.finalize(bytes(c.active), c.revision)
        assert not store.turns(sid)
        assert c.active and not c.closed
        assert any(e.get("event_type") == "SEMANTIC_UNDERSTANDING_HELD" for e in events)
    finally:
        await c.close()
        store.db.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("pause_confirmation", [False, True])
async def test_explicit_missing_reference_without_objectives_still_asks_clarification(
    tmp_path, pause_confirmation
):
    class MissingReference(VoiceFixture):
        async def understand(self, *args, **kwargs):
            out = await super().understand(*args)
            out["semantic"].update(
                speech_act="clarification_needed",
                intent="",
                objectives=[],
                understanding_status="PROVISIONAL",
            )
            return out

    store = Store(str(tmp_path / "missing-referent.db"))
    gateway = MissingReference()
    sent = []

    async def send(message):
        sent.append(message)

    session = store.session()["id"]
    controller = VoiceController(
        Engine(store, gateway),
        gateway,
        session,
        Settings(),
        "vad",
        "turn",
        "gemma",
        send,
    )
    controller.active.extend(bytes(32000))
    try:
        await controller.finalize(
            bytes(controller.active),
            controller.revision,
            pause_confirmation=pause_confirmation,
        )
        assert any(
            message.get("event_type") == "VOICE_CLARIFICATION_NEEDED"
            for message in sent
        )
        assert not store.turns(session)
        assert not store.rows("SELECT * FROM outbox")
    finally:
        await controller.close()
        store.db.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("resume_early", [False, True])
async def test_held_turn_asks_once_after_long_pause_without_committing(
    tmp_path, resume_early
):
    class Incomplete(VoiceFixture):
        async def understand(self, *args, **kwargs):
            out = await super().understand(*args)
            out["semantic"].update(
                speech_act="incomplete",
                objectives=[],
                understanding_status="PROVISIONAL",
            )
            return out

    class Speaker:
        def __init__(self):
            self.lines = []
            self.interruptions = 0
            self.last_ack = -7.0

        async def interrupt(self):
            self.interruptions += 1

        def offer(self, turn, state, valid, *, ack_allowed, text):
            assert not turn and not ack_allowed and valid()
            self.lines.append(text)

    store = Store(str(tmp_path / "clarify.sqlite"))
    gateway = Incomplete()
    speaker = Speaker()
    messages = []

    async def send(message):
        messages.append(message)

    session = store.session()["id"]
    controller = VoiceController(
        Engine(store, gateway),
        gateway,
        session,
        Settings(),
        "vad",
        "turn",
        "gemma",
        send,
        speaker=speaker,
    )
    try:
        voiced = b"\x01\x00" * 8000
        quiet = bytes(16000)
        await controller.apply_vad_window(
            voiced, [{"start": 0, "end": 0.5}], "fixture", 1
        )
        for _ in range(4):
            await controller.apply_vad_window(quiet, [], "fixture", 1)
            if controller.pending:
                await controller.pending
        assert not speaker.lines
        if resume_early:
            await controller.apply_vad_window(
                voiced, [{"start": 0, "end": 0.5}], "fixture", 1
            )
            assert controller.clarification_candidate_revision is None
            assert not speaker.lines
            return
        for _ in range(40):
            await controller.apply_vad_window(quiet, [], "fixture", 1)
            if controller.pending:
                await controller.pending
        prompts = [
            m
            for m in messages
            if m.get("event_type") == "VOICE_CLARIFICATION_NEEDED"
            and m.get("reason") == "prolonged_pause"
        ]
        assert len(prompts) == 1 and speaker.lines == [prompts[0]["text"]]
        assert not controller.active
        old_draft = controller.voice_state["draft_turn_id"]
        await controller.apply_vad_window(
            voiced, [{"start": 0, "end": 0.5}], "fixture", 1
        )
        assert controller.voice_state["draft_turn_id"] != old_draft
        assert not store.turns(session)
        assert not store.rows("SELECT * FROM outbox")
    finally:
        await controller.close()
        store.db.close()


@pytest.mark.asyncio
async def test_real_progress_waits_for_quiet_and_prefers_lookup_result(tmp_path):
    class Speaker:
        last_ack = -7.0

        def __init__(self):
            self.lines = []

        async def interrupt(self):
            pass

        def offer(self, turn, state, valid, *, ack_allowed, text, kind, progress_kind):
            assert valid() and not ack_allowed and kind == "progress"
            self.lines.append((progress_kind, text))

    store = Store(str(tmp_path / "progress.sqlite"))
    gateway = VoiceFixture()
    speaker = Speaker()

    async def send(message):
        pass

    session = store.session()["id"]
    controller = VoiceController(
        Engine(store, gateway),
        gateway,
        session,
        Settings(minimum_pause_seconds=5),
        "vad",
        "turn",
        "gemma",
        send,
        speaker=speaker,
    )
    try:
        speech = [{"start": 0.0, "end": 0.5}]
        await controller.apply_vad_window(bytes(16000), speech, "fixture", 1)
        revision = controller.revision
        controller.note_progress(
            "lookup-a", revision, "started", "I’m checking a source."
        )
        controller.note_progress(
            "lookup-a", revision, "result", "I found a possible match."
        )
        controller.note_progress(
            "lookup-b", revision, "started", "I’m checking another source."
        )
        assert speaker.lines == []
        await controller.apply_vad_window(bytes(16000), [], "fixture", 1)
        assert speaker.lines == []
        await controller.apply_vad_window(bytes(16000), [], "fixture", 1)
        await controller.apply_vad_window(bytes(16000), [], "fixture", 1)
        assert speaker.lines == [("result", "I found a possible match.")]
        await controller.apply_vad_window(bytes(16000), speech, "fixture", 1)
        controller.note_progress("lookup-stale", revision, "completed", "Stale.")
        await controller.apply_vad_window(bytes(16000), [], "fixture", 1)
        await controller.apply_vad_window(bytes(16000), [], "fixture", 1)
        assert speaker.lines == [("result", "I found a possible match.")]
        assert not store.turns(session)
    finally:
        await controller.close()
        store.db.close()
