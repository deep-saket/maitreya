import asyncio
import base64
import json
from types import SimpleNamespace

import pytest

from voice_agent import voice_speaker

TURN = {
    "session_id": "session",
    "turn_id": "turn",
    "request_id": "request",
    "response_epoch": 3,
    "semantic": {
        "speech_act": "question",
        "objectives": ["What is low-rank adaptation?"],
    },
}
STATE = {"draft_turn_id": "draft"}


class Harness:
    def __init__(self, monkeypatch):
        self.payload = None
        self.frames = []
        self.events = []
        self.calls = []
        self.fail = False
        self.hold = False
        engine = SimpleNamespace(store=SimpleNamespace(rows=self.rows), emit=self.emit)

        async def choose(gateway):
            return {"deployment_id": "pinned", "name": "Fixture TTS"}

        async def render(gateway, deployment_id, text):
            assert deployment_id == "pinned"
            self.calls.append(text)
            if self.fail:
                raise ValueError("fixture error")
            yield 16000, b"\x01\x00"
            if self.hold:
                await asyncio.sleep(5)
            yield 16000, b"\x02\x00"

        monkeypatch.setattr(voice_speaker, "choose_tts", choose)
        monkeypatch.setattr(voice_speaker, "stream_tts", render)
        monkeypatch.setattr(voice_speaker, "ACK_WAIT_SECONDS", 0.03)
        monkeypatch.setattr(voice_speaker, "POLL_SECONDS", 0.01)
        monkeypatch.setattr(voice_speaker, "REPLY_WAIT_SECONDS", 0.25)
        self.speaker = voice_speaker.VoiceSpeaker(engine, object(), self.send)

    async def send(self, frame):
        self.frames.append(frame)

    def emit(self, *args, **kwargs):
        self.events.append(kwargs["event_type"])

    def rows(self, query, args):
        assert args == ("session", "request")
        return [{"payload": json.dumps(self.payload)}] if self.payload else []

    def publish(self, text="Two plus two equals four.", **updates):
        self.payload = {
            "turn_id": "turn",
            "response_epoch": 3,
            "delivery_status": "PUBLISHED_UI",
            "response_type": "GENERAL_CONVERSATION",
            "text_content": text,
            **updates,
        }

    async def wait_for(self, event):
        async with asyncio.timeout(1):
            while not event():
                await asyncio.sleep(0.005)


@pytest.mark.asyncio
async def test_fast_reply_is_spoken_from_published_text_without_ack(monkeypatch):
    h = Harness(monkeypatch)
    h.publish()
    h.speaker.offer(TURN, STATE, lambda: True)
    await h.wait_for(lambda: any(x["type"] == "assistant_audio_done" for x in h.frames))
    assert h.calls == ["Two plus two equals four."]
    assert [base64.b64decode(x["data"]) for x in h.frames if "data" in x] == [
        b"\x01\x00",
        b"\x02\x00",
    ]
    assert "VOICE_REPLY_AUDIO_STARTED" in h.events
    await h.speaker.close()


@pytest.mark.asyncio
async def test_slow_useful_turn_acknowledges_then_speaks_final(monkeypatch):
    h = Harness(monkeypatch)
    h.speaker.offer(TURN, STATE, lambda: True)
    await h.wait_for(lambda: "VOICE_ACK_AUDIO_STARTED" in h.events)
    h.publish()
    await h.wait_for(lambda: "VOICE_REPLY_AUDIO_STARTED" in h.events)
    assert h.calls == ["Sure.", "Two plus two equals four."]
    assert {x["kind"] for x in h.frames if "kind" in x} == {"acknowledgment", "reply"}
    await h.speaker.close()


@pytest.mark.asyncio
async def test_resume_stops_audio_and_fences_stale_epoch(monkeypatch):
    h = Harness(monkeypatch)
    h.hold = True
    h.publish(response_epoch=2)
    h.speaker.offer(TURN, STATE, lambda: True)
    await h.wait_for(lambda: "VOICE_ACK_AUDIO_STARTED" in h.events)
    await h.speaker.interrupt()
    h.publish()
    await asyncio.sleep(0.06)
    assert h.calls == ["Sure."]
    assert h.frames[-1]["type"] == "assistant_audio_stop"
    assert not any(x.get("kind") == "reply" for x in h.frames)
    await h.speaker.close()


@pytest.mark.asyncio
async def test_no_ack_for_generic_lead_in_and_tts_failure_leaves_text(monkeypatch):
    h = Harness(monkeypatch)
    generic = {
        **TURN,
        "semantic": {
            "speech_act": "request",
            "objectives": ["Can you tell me something?"],
        },
    }
    h.speaker.offer(generic, STATE, lambda: True)
    await asyncio.sleep(0.07)
    assert not h.calls
    h.fail = True
    h.publish()
    await h.wait_for(
        lambda: any(x["type"] == "assistant_audio_unavailable" for x in h.frames)
    )
    assert h.payload["text_content"] == "Two plus two equals four."
    await h.speaker.close()


@pytest.mark.asyncio
async def test_selected_progress_cannot_delay_published_reply(monkeypatch):
    h = Harness(monkeypatch)
    h.hold = True
    from voice_agent.voice_progress import ProgressCandidate

    def progress(can_filler):
        return ProgressCandidate("lookup", 3, "completed", "I found a result.")

    h.speaker.offer(TURN, STATE, lambda: True, progress=progress)
    await h.wait_for(lambda: "VOICE_PROGRESS_AUDIO_STARTED" in h.events)
    h.hold = False
    h.publish()
    await h.wait_for(lambda: "VOICE_REPLY_AUDIO_STARTED" in h.events)
    assert h.calls == ["I found a result.", "Two plus two equals four."]
    started = next(m for m in h.frames if m.get("kind") == "progress")
    assert {
        "type": "assistant_audio_stop",
        "playback_id": started["playback_id"],
    } in h.frames
    await h.speaker.close()


@pytest.mark.asyncio
async def test_reply_waits_for_prior_synthesis_transport_cleanup(monkeypatch):
    h = Harness(monkeypatch)
    cleanup_entered = asyncio.Event()
    cleanup_release = asyncio.Event()
    started = []

    async def stream(gateway, deployment, text):
        started.append(text)
        try:
            yield 16000, b"\x01\x00"
            if text == "Sure.":
                await asyncio.sleep(5)
        finally:
            if text == "Sure.":
                cleanup_entered.set()
                await cleanup_release.wait()

    monkeypatch.setattr(voice_speaker, "stream_tts", stream)
    h.speaker.offer(TURN, STATE, lambda: True)
    try:
        await h.wait_for(lambda: "VOICE_ACK_AUDIO_STARTED" in h.events)
        h.publish()
        await asyncio.wait_for(cleanup_entered.wait(), 1)
        await asyncio.sleep(0.03)
        assert started == ["Sure."]
        cleanup_release.set()
        await h.wait_for(lambda: "VOICE_REPLY_AUDIO_STARTED" in h.events)
        assert started == ["Sure.", "Two plus two equals four."]
    finally:
        cleanup_release.set()
        await h.speaker.close()


@pytest.mark.asyncio
async def test_browser_receipt_records_only_completed_synthesis_segments(monkeypatch):
    h = Harness(monkeypatch)
    monkeypatch.setattr(
        voice_speaker, "speech_segments", lambda _: ["First.", "Second."]
    )
    reached_second = asyncio.Event()

    async def stream(gateway, deployment, text):
        yield 16000, b"\0\0" * 16000
        if text == "Second.":
            reached_second.set()
            await asyncio.sleep(5)

    monkeypatch.setattr(voice_speaker, "stream_tts", stream)
    emitted = []
    h.speaker.event = lambda state, kind, playback_id=None, **details: emitted.append(
        (kind, details)
    )
    h.publish(response_id="response-1")
    h.speaker.offer(TURN, STATE, lambda: True)
    await asyncio.wait_for(reached_second.wait(), 1)
    playback_id = h.speaker.playback_id
    await h.speaker.interrupt()
    h.speaker.browser_progress(playback_id, 2000, 0, "completed")
    assert not any(kind == "VOICE_BROWSER_PLAYBACK_PROGRESS" for kind, _ in emitted)
    h.speaker.browser_progress(playback_id, 1250, 750, "interrupted")
    h.speaker.browser_progress(playback_id, 1250, 750, "interrupted")
    receipts = [
        details
        for kind, details in emitted
        if kind == "VOICE_BROWSER_PLAYBACK_PROGRESS"
    ]
    assert len(receipts) == 1
    assert receipts[0]["response_id"] == "response-1"
    assert receipts[0]["fully_rendered_text"] == "First."
    assert receipts[0]["partial_phrase"]
    assert receipts[0]["queued_ms"] == 750
    await h.speaker.close()
