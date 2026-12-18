"""Bounded continuous perception controller outside LangGraph.

VAD runs on 500 ms windows. A pause starts an exact-deployment acoustic turn
check; speech resumption invalidates pending work. No assistant playback exists.
"""

import asyncio
import base64
import io
import json
import time
import wave
from contextlib import suppress

from websockets.exceptions import ConnectionClosed

from .contracts import (
    NON_FINAL_UNDERSTANDING_ERROR,
    PAUSE_NOT_CONFIRMED,
    VOICE_REFERENCE_REQUIRED,
    Input,
)
from .foundation import GatewayError, RealtimeWorkerUnavailable
from .storage import now, redact, uid

ACOUSTIC_CHECK_TIMEOUT_SECONDS = 3.0
VAD_WINDOW_BYTES = 16000  # 500 ms PCM16 at 16 kHz
VAD_CATCHUP_FRAMES = 24
VAD_MAX_BATCH_WINDOWS = 3


def pcm_wav(pcm: bytes) -> str:
    output = io.BytesIO()
    with wave.open(output, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(pcm)
    return "data:audio/wav;base64," + base64.b64encode(output.getvalue()).decode()


class VoiceController:
    def __init__(
        self,
        engine,
        gateway,
        session_id,
        configuration,
        vad_id,
        turn_id,
        understanding_id,
        send,
    ):
        self.engine, self.gateway, self.session_id = engine, gateway, session_id
        self.configuration = configuration.model_copy(deep=True)
        self.vad_id, self.turn_id, self.understanding_id = (
            vad_id,
            turn_id,
            understanding_id,
        )
        self.send = send
        self.queue = asyncio.Queue(maxsize=100)  # at most four seconds at 40 ms/frame
        self.window = bytearray()
        self.active = bytearray()
        self.pre_roll = bytearray()
        self.revision = 0
        self.speech = False
        self.silence_seconds = 0.0
        self.discarding_overlong_turn = False
        self.latest_resume_offset: int | None = None
        self.pending = None
        self.checked_revision = None
        self.held_turn = None
        self.provisional_task = None
        self.provisional_at = 0.0
        self.provisional_bytes = 0
        self.playback_simulated = False
        self.closed = False
        self.failed = False
        self.received_bytes = 0
        self.analyzed_bytes = 0
        self.barrier_watermark = 0
        self.analysis_changed = asyncio.Event()
        self.voice_state = {
            "trace_id": uid(),
            "request_id": uid(),
            "turn_id": uid(),
            "session_id": session_id,
        }
        self.engine.store.write(
            "INSERT INTO traces VALUES(?,?,?,?,?,?,?)",
            (
                self.voice_state["trace_id"],
                session_id,
                self.voice_state["request_id"],
                json.dumps(
                    {"replay_available": False, "input_mode": "continuous_audio"}
                ),
                configuration.model_dump_json(),
                now(),
                "running",
            ),
        )
        self.version = 0

    async def event(self, kind, payload=None):
        payload = redact(payload or {})
        if self.engine.on_voice_event:
            self.engine.on_voice_event(
                self.session_id, kind, self.voice_state, self.revision
            )
        self.version += 1
        self.engine.emit(
            self.voice_state,
            "voice-controller",
            "completed",
            {"state_version": self.version - 1},
            {
                "state_version": self.version,
                "turn_revision": self.revision,
                **(payload or {}),
            },
            time.monotonic(),
            event_type=kind,
        )
        await self.send(
            {
                "type": "voice_status",
                "event_type": kind,
                "revision": self.revision,
                **(payload or {}),
            }
        )

    def enqueue(self, pcm):
        if self.closed:
            raise ValueError("Voice session is closed.")
        try:
            self.queue.put_nowait(pcm)
            self.received_bytes += len(pcm)
        except asyncio.QueueFull:
            raise ValueError(
                "Audio processing fell behind; session aborted without dropping frames."
            ) from None

    async def invalidate(self):
        self.held_turn = None
        if self.provisional_task and not self.provisional_task.done():
            self.provisional_task.cancel()
        self.revision += 1
        self.analysis_changed.set()
        if self.pending and not self.pending.done():
            self.pending.cancel()
            await self.event(
                "REVISION_INVALIDATED", {"reason": "Speech resumed before commitment"}
            )

    async def run(self):
        await self.event(
            "VOICE_SESSION_STARTED",
            {
                "boundary": "automatic acoustic endpointing",
                "assistant_speech": "unavailable",
            },
        )
        try:
            while True:
                flush_partial = self.barrier_watermark > self.analyzed_bytes
                try:
                    frame = (
                        await asyncio.wait_for(self.queue.get(), 0.1)
                        if flush_partial
                        else await self.queue.get()
                    )
                except TimeoutError:
                    frame = b""
                self.window.extend(frame)
                if self.queue.qsize() >= VAD_CATCHUP_FRAMES:
                    # Catch up on buffered frames without replacing or skipping
                    # them. Normal real-time input keeps the original 500 ms cadence.
                    with suppress(asyncio.QueueEmpty):
                        while (
                            len(self.window) < VAD_WINDOW_BYTES * VAD_MAX_BATCH_WINDOWS
                        ):
                            self.window.extend(self.queue.get_nowait())
                full_windows = len(self.window) // VAD_WINDOW_BYTES
                if full_windows:
                    length = min(full_windows, VAD_MAX_BATCH_WINDOWS) * VAD_WINDOW_BYTES
                elif flush_partial and self.window and not frame:
                    length = len(self.window)
                else:
                    continue
                batch = bytes(self.window[:length])
                del self.window[:length]
                batch_windows = (length + VAD_WINDOW_BYTES - 1) // VAD_WINDOW_BYTES
                if any(batch):
                    result = await self.gateway.speech(
                        Input(audio=pcm_wav(batch), deployment_id=self.vad_id), "vad"
                    )
                    segments = result.get("result", {}).get("segments", [])
                    detection_source = "foundation_vad"
                else:
                    segments = []
                    detection_source = "digital_silence"
                for offset in range(0, length, VAD_WINDOW_BYTES):
                    window = batch[offset : offset + VAD_WINDOW_BYTES]
                    if batch_windows == 1:
                        local_segments = segments
                    else:
                        start = offset / 32000
                        end = (offset + len(window)) / 32000
                        local_segments = [
                            {
                                "start": max(interval["start"], start) - start,
                                "end": min(interval["end"], end) - start,
                            }
                            for interval in segments
                            if interval["start"] < end and interval["end"] > start
                        ]
                    await self.apply_vad_window(
                        window, local_segments, detection_source, batch_windows
                    )
        except asyncio.CancelledError:
            raise
        except Exception:
            self.failed = True
            raise
        finally:
            await self.close()

    async def apply_vad_window(self, window, segments, detection_source, batch_windows):
        has_speech = bool(segments)
        # A detector can observe additional silence even when the audio
        # buffer is full. Padding must not invalidate an otherwise valid clip.
        pause_buffer = max(3.0, self.configuration.minimum_pause_seconds + 1)
        cap = self.configuration.max_audio_seconds * 32000
        if self.active and (has_speech or self.silence_seconds < pause_buffer):
            # Padding at the end can be trimmed. Delay overflow detection
            # until actual speech resumes or grows past the ceiling.
            remaining = cap - len(self.active)
            if has_speech and len(window) > remaining:
                await self.invalidate()
                self.active.clear()
                self.pre_roll.clear()
                self.speech = False
                self.silence_seconds = 0
                self.provisional_bytes = 0
                self.discarding_overlong_turn = True
                self.latest_resume_offset = None
                await self.event(
                    "TURN_ABORTED",
                    {
                        "reason": "Maximum turn duration exceeded",
                        "capture_continues": True,
                    },
                )
            else:
                self.active.extend(window[:remaining])
        await self.send(
            {
                "type": "voice_status",
                "event_type": "VAD_WINDOW",
                "speech_activity": has_speech,
                "segments": segments,
                "vad_probability": None,
                "detection_source": detection_source,
                "vad_batch_windows": batch_windows,
                "revision": self.revision,
            }
        )
        if self.discarding_overlong_turn:
            # Do not promote the tail of an aborted utterance into a new
            # turn. Rearm only after an actual VAD pause.
            self.silence_seconds = (
                0 if has_speech else self.silence_seconds + len(window) / 32000
            )
            if self.silence_seconds >= self.configuration.minimum_pause_seconds:
                self.discarding_overlong_turn = False
                self.silence_seconds = 0
                await self.event("LISTENING_REARMED")
            self.analyzed_bytes += len(window)
            self.analysis_changed.set()
            return
        if has_speech:
            if not self.speech:
                await self.invalidate()
                if not self.active:
                    self.latest_resume_offset = None
                    self.voice_state["draft_turn_id"] = uid()
                else:
                    self.latest_resume_offset = max(0, len(self.active) - len(window))
                await self.event("SPEECH_RESUMED" if self.active else "SPEECH_STARTED")
                if self.playback_simulated:
                    await self.event(
                        "SIMULATED_BARGE_IN",
                        {"simulation": True, "playback_active": True},
                    )
            if not self.active:
                self.active.extend(self.pre_roll)
                self.active.extend(window)
            self.speech = True
            self.silence_seconds = 0
        elif self.active:
            self.silence_seconds += len(window) / 32000
            if self.speech:
                self.speech = False
                await self.event("PAUSE_CANDIDATE")
            if (
                self.silence_seconds >= self.configuration.minimum_pause_seconds
                and self.checked_revision != self.revision
                and (self.pending is None or self.pending.done())
            ):
                revision = self.revision
                self.checked_revision = revision
                candidate = bytes(self.active)
                self.pending = asyncio.create_task(self.finalize(candidate, revision))
            elif (
                self.held_turn
                and self.held_turn[0] == self.revision
                and self.silence_seconds >= pause_buffer
                and (self.pending is None or self.pending.done())
            ):
                _, clip = self.held_turn
                self.held_turn = None
                self.pending = asyncio.create_task(
                    self.finalize(clip, self.revision, pause_confirmation=True)
                )
        if (
            self.configuration.partial_understanding_enabled
            and (self.pending is None or self.pending.done())
            and self.engine.on_provisional
            and self.active
            and len(self.active) - self.provisional_bytes
            >= self.configuration.partial_understanding_min_audio_seconds * 32000
            and time.monotonic() - self.provisional_at
            >= self.configuration.partial_understanding_interval_seconds
            and (self.provisional_task is None or self.provisional_task.done())
        ):
            self.provisional_at = time.monotonic()
            self.provisional_bytes = len(self.active)
            self.provisional_task = asyncio.create_task(
                self.snapshot(bytes(self.active), self.revision)
            )
        self.pre_roll = bytearray(window[-8000:])
        self.analyzed_bytes += len(window)
        self.analysis_changed.set()

    async def snapshot(self, pcm, revision):
        try:
            out = await self.engine.on_provisional(
                self.session_id,
                pcm_wav(pcm),
                revision,
                {
                    **self.voice_state,
                    "audio_boundary_ms": len(pcm) // 32,
                },
                self.configuration,
                self.understanding_id,
                lambda: not self.closed and self.revision == revision,
                self.silence_seconds,
                self.speech,
            )
            if out is not None and not self.closed and revision == self.revision:
                await self.send(
                    {
                        "type": "provisional_understanding",
                        "revision": revision,
                        "mode": "partial_audio_snapshot_not_native_streaming",
                        **out,
                    }
                )
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 — experimental snapshot failures do not commit or stop capture
            if not self.closed:
                await self.event(
                    "PROVISIONAL_UNDERSTANDING_FAILED",
                    {
                        "reason": "Snapshot inference failed; final audio path remains separate."
                    },
                )

    async def commitment_barrier(self, revision):
        """Classify all PCM received when final understanding becomes ready.

        This finite watermark is the input cutoff for this commitment. Later
        input is still monitored for detected resumption while the barrier waits.
        """
        watermark = self.received_bytes
        self.barrier_watermark = max(self.barrier_watermark, watermark)
        async with asyncio.timeout(self.configuration.timeout_seconds):
            while (
                not self.closed
                and revision == self.revision
                and self.analyzed_bytes < watermark
            ):
                self.analysis_changed.clear()
                await self.analysis_changed.wait()
        return not self.closed and revision == self.revision

    async def finalize(self, pcm, revision, pause_confirmation=False):
        if self.provisional_task and not self.provisional_task.done():
            self.provisional_task.cancel()
            with suppress(asyncio.CancelledError):
                await self.provisional_task
        try:
            if pause_confirmation:
                if revision != self.revision or self.closed:
                    return
                await self.event(
                    "SILENCE_CONFIRMATION_REQUESTED",
                    {
                        "silence_seconds": self.silence_seconds,
                        "input_audio_seconds": len(pcm) / 32000,
                    },
                )
            else:
                await self.event(
                    "TURN_CHECK_REQUESTED",
                    {
                        "input_audio_seconds": len(pcm) / 32000,
                        "turn_deployment_id": self.turn_id,
                    },
                )
                try:
                    async with asyncio.timeout(ACOUSTIC_CHECK_TIMEOUT_SECONDS):
                        result = await self.gateway.speech(
                            Input(audio=pcm_wav(pcm), deployment_id=self.turn_id),
                            "turn_completion",
                        )
                except (GatewayError, OSError, ConnectionClosed) as error:
                    if self.closed or revision != self.revision:
                        return
                    self.held_turn = (revision, pcm)
                    detail = {
                        "turn_deployment_id": self.turn_id,
                        "input_audio_seconds": len(pcm) / 32000,
                        "failure_kind": type(error).__name__,
                        "reason": "Waiting for a longer pause to check the same turn.",
                    }
                    if isinstance(error, RealtimeWorkerUnavailable):
                        detail["gateway_close_code"] = 1011
                    await self.event("TURN_CHECK_UNAVAILABLE", detail)
                    return
                signals = [
                    e for e in result.get("events", []) if e.get("type") == "turn"
                ]
                signal = signals[-1] if signals else None
                if revision != self.revision or self.closed:
                    return
                await self.event("TURN_MODEL_RESULT", {"prediction": signal})
                # Scores are model scores, not calibrated probabilities.
                complete = (
                    signal
                    and signal.get("state") == "complete"
                    and (
                        signal.get("confidence") is None
                        or signal["confidence"]
                        >= self.configuration.turn_completion_threshold
                    )
                )
                if not complete:
                    self.held_turn = (revision, pcm)
                    await self.event(
                        "TURN_INCOMPLETE",
                        {
                            "extended_pause_seconds": max(
                                3.0, self.configuration.minimum_pause_seconds + 1
                            )
                        },
                    )
                    return
                await self.event("END_OF_TURN_DETECTED")

            async def confirm_audio(clip):
                return await self.engine.execute(
                    self.session_id,
                    Input(
                        audio=pcm_wav(clip),
                        deployment_id=self.understanding_id,
                        boundary="automatic_turn",
                    ),
                    self.configuration,
                    guard=lambda: self.commitment_barrier(revision),
                    revision=revision,
                    pause_confirmation=pause_confirmation,
                )

            out = await confirm_audio(pcm)
            offset = self.latest_resume_offset
            if (
                pause_confirmation
                and out.get("error") == PAUSE_NOT_CONFIRMED
                and offset is not None
                and offset > 0
                and len(pcm) - offset >= 40000
                and not self.closed
                and revision == self.revision
            ):
                # A longer earlier hesitation can make the joined clip look
                # incomplete even when the newest spoken part is self-contained.
                # This checks a different slice once, never a failed inference.
                await self.event(
                    "RESUMED_SPEECH_CONFIRMATION_REQUESTED",
                    {"audio_start_ms": offset // 32, "audio_end_ms": len(pcm) // 32},
                )
                out = await confirm_audio(pcm[offset:])
            if pause_confirmation and not out.get("turn"):
                if not self.closed and revision == self.revision:
                    await self.event(
                        "SILENCE_CONFIRMATION_HELD",
                        {
                            "reason": out.get("error")
                            or "No complete request was confirmed."
                        },
                    )
                return
            if not out.get("turn") and out.get("error") == VOICE_REFERENCE_REQUIRED:
                if not self.closed and revision == self.revision:
                    await self.event(
                        "VOICE_CLARIFICATION_NEEDED",
                        {
                            "text": "Which model, paper, or topic do you mean?",
                            "turn_committed": False,
                        },
                    )
                return
            if (
                not out.get("turn")
                and out.get("error") == NON_FINAL_UNDERSTANDING_ERROR
            ):
                if not self.closed and revision == self.revision:
                    # Keep the candidate only for actually resumed speech. Do
                    # not ask the model again on repeated silence alone.
                    await self.event(
                        "SEMANTIC_UNDERSTANDING_HELD",
                        {
                            "reason": "Acoustic end detected, but the thought was unfinished."
                        },
                    )
                return
            if not self.closed and revision == self.revision:
                # A rejected model result ends this attempt as well. Retaining
                # active audio here would silently rerun inference every pause.
                self.active.clear()
                self.provisional_bytes = 0
                self.speech = False
                self.silence_seconds = 0
                if self.engine.on_voice_event:
                    self.engine.on_voice_event(
                        self.session_id, "TURN_FINISHED", self.voice_state, revision
                    )
            await self.send({"type": "result", **out})
        except asyncio.CancelledError:
            raise
        except Exception as e:  # noqa: BLE001 — transport/graph boundary records unexpected failures
            if self.closed or revision != self.revision:
                return
            self.active.clear()
            self.provisional_bytes = 0
            self.speech = False
            self.silence_seconds = 0
            self.failed = True
            await self.event("VOICE_PROCESSING_FAILED", {"error": str(e)})
            await self.send(
                {
                    "type": "error",
                    "message": "Voice processing failed. Inspect the trace; no automatic retry of semantic inference occurred.",
                }
            )

    async def close(self):
        if self.closed:
            return
        self.closed = True
        self.held_turn = None
        if self.engine.on_voice_event:
            self.engine.on_voice_event(
                self.session_id, "VOICE_SESSION_CLOSED", self.voice_state, self.revision
            )
        if self.provisional_task:
            self.provisional_task.cancel()
            with suppress(asyncio.CancelledError):
                await self.provisional_task
        self.analysis_changed.set()
        incomplete = bool(self.active) or bool(self.pending and not self.pending.done())
        if self.pending:
            self.pending.cancel()
            with suppress(asyncio.CancelledError):
                await self.pending
        self.active.clear()
        self.window.clear()
        self.pre_roll.clear()
        while not self.queue.empty():
            self.queue.get_nowait()
        self.engine.store.write(
            "UPDATE traces SET status=? WHERE id=?",
            (
                "aborted" if self.failed or incomplete else "completed",
                self.voice_state["trace_id"],
            ),
        )
