import asyncio

import pytest
from test_voice_speaker import TURN, Harness
from voice_agent.contracts import Settings
from voice_agent.core import Engine
from voice_agent.response.schemas import EarlyResponseContext
from voice_agent.storage import Store
from voice_agent.voice import VoiceController

from voice_agent import voice_speaker


def prefix_state():
    return {
        "session_id": "session",
        "draft_turn_id": "draft",
        "turn_revision": 1,
        "chunk_id": "old",
    }


def committed_turn():
    return {**TURN, "call_draft_id": "draft", "turn_revision": 1}


@pytest.mark.asyncio
async def test_prefix_keeps_playing_while_final_text_is_not_published(monkeypatch):
    h = Harness(monkeypatch)
    h.hold = True
    try:
        h.speaker.offer(
            {},
            prefix_state(),
            lambda: True,
            text="An early opening.",
            kind="progress",
            progress_kind="answer_prefix",
        )
        await h.wait_for(lambda: "VOICE_PROGRESS_AUDIO_STARTED" in h.events)
        playback_id = h.speaker.playback_id
        generation = h.speaker.generation
        h.speaker.offer(committed_turn(), prefix_state(), lambda: True)
        await asyncio.sleep(0.06)
        assert h.speaker.generation == generation
        assert h.speaker.playback_id == playback_id
        assert h.speaker.reply_waiter and not h.speaker.reply_waiter.done()
        assert not any(frame["type"] == "assistant_audio_stop" for frame in h.frames)
        h.hold = False
        h.publish("The complete final answer.")
        await h.wait_for(lambda: "VOICE_REPLY_AUDIO_STARTED" in h.events)
        assert any(
            frame.get("type") == "assistant_audio_stop"
            and frame.get("playback_id") == playback_id
            for frame in h.frames
        )
        assert h.calls == ["An early opening.", "The complete final answer."]
    finally:
        await h.speaker.close()


@pytest.mark.asyncio
async def test_resumption_cancels_deferred_reply_watcher(monkeypatch):
    h = Harness(monkeypatch)
    h.hold = True
    try:
        h.speaker.offer(
            {},
            prefix_state(),
            lambda: True,
            text="An early opening.",
            kind="progress",
            progress_kind="answer_prefix",
        )
        await h.wait_for(lambda: "VOICE_PROGRESS_AUDIO_STARTED" in h.events)
        h.speaker.offer(committed_turn(), prefix_state(), lambda: True)
        await h.speaker.interrupt()
        h.publish()
        await asyncio.sleep(0.06)
        assert h.speaker.reply_waiter is None
        assert "VOICE_REPLY_AUDIO_STARTED" not in h.events
        assert h.calls == ["An early opening."]
    finally:
        await h.speaker.close()


@pytest.mark.asyncio
async def test_interim_start_deadline_does_not_cut_an_already_started_stream(
    monkeypatch,
):
    h = Harness(monkeypatch)

    async def render(*args):
        yield 16000, b"\x01\x00" * 320
        await asyncio.sleep(0.06)
        yield 16000, b"\x02\x00" * 320

    monkeypatch.setattr(voice_speaker, "ACK_START_DEADLINE_SECONDS", 0.02)
    monkeypatch.setattr(voice_speaker, "INTERIM_STREAM_SECONDS", 0.3)
    monkeypatch.setattr(voice_speaker, "stream_tts", render)
    try:
        h.speaker.offer(
            {},
            prefix_state(),
            lambda: True,
            text="An early opening.",
            kind="progress",
            progress_kind="answer_prefix",
        )
        await h.wait_for(
            lambda: any(frame["type"] == "assistant_audio_done" for frame in h.frames)
        )
        assert (
            len([frame for frame in h.frames if frame["type"] == "assistant_audio"])
            == 2
        )
    finally:
        await h.speaker.close()


@pytest.mark.asyncio
async def test_slow_first_interim_frame_expires_without_audio(monkeypatch):
    h = Harness(monkeypatch)

    async def render(*args):
        await asyncio.sleep(0.08)
        yield 16000, b"\x01\x00" * 320

    monkeypatch.setattr(voice_speaker, "ACK_START_DEADLINE_SECONDS", 0.02)
    monkeypatch.setattr(voice_speaker, "stream_tts", render)
    try:
        h.speaker.offer(
            {},
            prefix_state(),
            lambda: True,
            text="An early opening.",
            kind="progress",
            progress_kind="answer_prefix",
        )
        await h.wait_for(lambda: "VOICE_EARLY_SPEECH_DISCARDED" in h.events)
        assert not any(frame["type"] == "assistant_audio" for frame in h.frames)
    finally:
        await h.speaker.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("compatible_chunks", [1, 15, 16])
async def test_withdrawal_after_compatible_chunk_stops_original_buffered_audio(
    tmp_path, monkeypatch, compatible_chunks
):
    h = Harness(monkeypatch)
    h.hold = True
    store = Store(str(tmp_path / "three-chunks.sqlite"))
    sid = store.session()["id"]

    async def send(message):
        pass

    controller = VoiceController(
        Engine(store, None),
        None,
        sid,
        Settings(),
        "vad",
        "turn",
        "model",
        send,
        speaker=h.speaker,
    )
    controller.revision = 1
    controller.voice_state["draft_turn_id"] = "draft"

    class Planner:
        async def propose(self, *args, **kwargs):
            return None

    async def chunk(name, objective):
        context = EarlyResponseContext(
            session_id=sid,
            draft_id="draft",
            chunk_id=name,
            turn_revision=1,
            audio_boundary_ms=1000,
            objective=objective,
        )
        controller.prepare_early_response(
            Planner(), context, dict(controller.voice_state)
        )
        await controller.early_task

    try:
        await chunk("old", "What is LoRA?")
        h.speaker.offer(
            {},
            {**controller.voice_state, "chunk_id": "old", "turn_revision": 1},
            lambda: True,
            text="An early opening.",
            kind="progress",
            progress_kind="answer_prefix",
        )
        await h.wait_for(lambda: "VOICE_PROGRESS_AUDIO_STARTED" in h.events)
        old_id = h.speaker.playback_id

        def old_buffer_stopped():
            return any(
                frame.get("type") == "assistant_audio_stop"
                and frame.get("playback_id") == old_id
                for frame in h.frames
            )

        for number in range(compatible_chunks):
            await chunk(f"compatible-{number}", "What is LoRA?")
        assert len(controller.valid_early_chunks) <= 16
        if compatible_chunks < 16:
            assert h.speaker.playback_id == old_id
            assert not old_buffer_stopped()
        else:
            await h.wait_for(old_buffer_stopped)
            assert "old" not in controller.valid_early_chunks
        await chunk("withdrawn", None)
        await h.wait_for(old_buffer_stopped)
        assert controller.valid_early_chunks == {"withdrawn"}
    finally:
        await controller.close()
        await h.speaker.close()
        store.db.close()
