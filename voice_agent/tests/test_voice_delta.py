import asyncio
from types import SimpleNamespace

import pytest
from voice_agent.contracts import Settings
from voice_agent.foundation import validate_audio
from voice_agent.prompts.registry import PromptRegistry
from voice_agent.storage import Store
from voice_agent.voice import VoiceController


async def _ignore(message):
    pass


@pytest.mark.asyncio
async def test_delta_snapshot_respects_cursor_across_failure_correction_and_resumption():
    seen = []
    events = []

    async def infer(session, audio, revision, state, cfg, deployment, valid, *rest):
        seen.append((validate_audio(audio)[1], dict(state), revision))
        if len(seen) == 2:
            raise RuntimeError("failed prediction")
        operation = "add" if len(seen) == 1 else "revise"
        return {"proposal": {"operation": operation}}

    def emit(*args, **kwargs):
        events.append(kwargs.get("event_type"))

    engine = SimpleNamespace(
        on_provisional=infer,
        emit=emit,
        on_voice_event=None,
        store=SimpleNamespace(write=lambda *args: None),
    )
    c = VoiceController(
        engine,
        None,
        "sid",
        Settings(),
        "vad",
        "turn",
        "model",
        _ignore,
        listener_recorder=lambda pcm: "clip",
        snapshot_input_mode="delta",
    )
    await c.snapshot(bytes(64000), 0)
    await c.snapshot(bytes(128000), 0)
    assert c.provisional_bytes == 64000
    await c.invalidate()
    await c.snapshot(bytes(192000), 1)
    assert c.provisional_bytes == 192000
    assert [
        (
            d,
            s["snapshot_input_start_ms"],
            s["snapshot_input_end_ms"],
            s["previous_processed_ms"],
            rev,
        )
        for d, s, rev in seen
    ] == [(2, 0, 2000, 0, 0), (2.5, 1500, 4000, 2000, 0), (4.5, 1500, 6000, 2000, 1)]


@pytest.mark.asyncio
async def test_invalidated_inflight_snapshot_never_advances_cursor():
    started = asyncio.Event()

    async def infer(*args):
        started.set()
        await asyncio.Event().wait()

    engine = SimpleNamespace(
        on_provisional=infer,
        store=SimpleNamespace(write=lambda *args: None),
        emit=lambda *args, **kwargs: None,
        on_voice_event=None,
    )
    c = VoiceController(
        engine,
        None,
        "sid",
        Settings(),
        "vad",
        "turn",
        "model",
        _ignore,
        snapshot_input_mode="delta",
    )
    c.provisional_task = asyncio.create_task(c.snapshot(bytes(64000), 0))
    await started.wait()
    await c.invalidate()
    with pytest.raises(asyncio.CancelledError):
        await c.provisional_task
    assert c.provisional_bytes == 0


def test_delta_instruction_is_additive_to_custom_prompt():
    store = Store(":memory:")
    try:
        reg = PromptRegistry(store)
        profile = "module1_voice_proposal"
        custom = reg.draft(profile, "Custom {{context}}")
        reg.activate(profile, custom["version"])
        rendered = reg.compose(
            profile, context={"audio_slice": {"snapshot_input_mode": "delta"}}
        )
        assert rendered["rendered"].startswith("Custom")
        assert "overlap" in rendered["rendered"]
        assert reg.snapshot(profile)["template"] == "Custom {{context}}"
        assert "overlap" not in reg.compose(profile)["rendered"]
    finally:
        store.db.close()


@pytest.mark.asyncio
async def test_failed_snapshot_is_not_resubmitted_for_silence_only(tmp_path):
    from voice_agent.core import Engine

    store = Store(str(tmp_path / "no-silence-retry.sqlite"))
    calls = []

    async def infer(*args):
        calls.append(args[2])
        raise ValueError("fixture failure")

    engine = Engine(store, None)
    engine.on_provisional = infer
    controller = VoiceController(
        engine,
        None,
        store.session()["id"],
        Settings(
            partial_understanding_enabled=True,
            partial_understanding_min_audio_seconds=1,
            minimum_pause_seconds=5,
        ),
        "vad",
        "turn",
        "model",
        _ignore,
    )
    try:
        for _ in range(2):
            await controller.apply_vad_window(
                bytes(16000), [{"start": 0, "end": 0.5}], "fixture", 1
            )
            await asyncio.sleep(0)
        await controller.provisional_task
        for _ in range(6):
            controller.provisional_at = 0
            await controller.apply_vad_window(bytes(16000), [], "fixture", 1)
            await asyncio.sleep(0)
        assert len(calls) == 1
        assert controller.provisional_bytes == 0
        controller.provisional_at = 0
        await controller.apply_vad_window(
            bytes(16000), [{"start": 0, "end": 0.5}], "fixture", 1
        )
        await controller.provisional_task
        assert len(calls) == 2
    finally:
        await controller.close()
        store.db.close()
